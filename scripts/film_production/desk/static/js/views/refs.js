// Film Desk: the references (#/p/<name>/refs). Cast, locations, each scene's look references and stills by version,
// and the inbox where new files arrive and are put to use.

import { api } from "../api.js";
import { h, add, clear, fmt, pill, button, section, field, emptyState, errorText, toast, modal, mediaThumb, openFile, fileGrid, spinner, discussButton, projectPath } from "../ui.js";
import { askVerdict } from "./film.js";
import { openCastForm, openLocationForm, openLibraryForm, openLibraryAdd } from "../forms.js";
import { reportsBlock } from "../panels.js";
import { reviewButton } from "../runs.js";
import { routineButton } from "../routines.js";

const ACCEPT = ".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.mov,.m4v,.wav,.mp3,.flac,.ogg,.m4a";
const SHOW_FIRST = 60;
const KINDS = [["refs", "Look references"], ["stills", "Stills"]];
const ROLES = [
  { id: "sheet", label: "Cast sheet", who: "Character", fileKind: "image", pool: "cast", has: (c) => !!c.sheet, send: (project, name, path) => api.castAdd(project, { name, sheet: path }) },
  { id: "voice", label: "Cast voice", who: "Character", fileKind: "audio", pool: "cast", has: (c) => !!c.voice, send: (project, name, path) => api.castAdd(project, { name, voice: path }) },
  { id: "plate", label: "Location plate", who: "Place", fileKind: "image", pool: "locations", has: (l) => !!l.plate, send: (project, name, path) => api.locationAdd(project, { name, plate: path }) },
];

let live = null;
// live: {el, project, ctx, data, sig, chosen: Map, cache: Map, resolved: Map, showAll: Set, uploading, modals,
//        deferred, deferForce, refreshing, again, againForce, busy, report: [], seq}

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

function chosenFor(L, sceneId, kind, block) {
  const versions = (block && block.versions) || [];
  const key = `${sceneId}|${kind}`;
  const picked = L.chosen.get(key);
  if (picked && versions.some((v) => v.v === picked)) return picked;
  if (block && block.current && versions.some((v) => v.v === block.current)) return block.current;
  return versions.length ? versions[versions.length - 1].v : null;
}

/** The version folders being shown now, so their file lists can be read before a redraw. */
function shownPaths(L, data) {
  const out = [];
  for (const sc of data.scenes || []) {
    for (const [kind] of KINDS) {
      const block = sc[kind];
      const v = block && chosenFor(L, sc.id, kind, block);
      const version = v && block.versions.find((x) => x.v === v);
      const f = version && version.file;
      if (f && f.exists && f.kind === "folder" && !out.includes(f.path)) out.push(f.path);
    }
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
    const [next, model] = await Promise.all([api.refs(L.project), api.model(L.project).catch(() => null)]);
    if (live !== L) return;
    next.model = model; // the library entries and the vocabularies, for the Library section and the forms
    const before = new Map(L.resolved);
    L.cache = new Map();
    L.resolved = new Map();
    const paths = shownPaths(L, next);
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

async function whileModal(fn) {
  const L = live;
  L.modals += 1;
  try {
    return await fn();
  } finally {
    L.modals -= 1;
    release();
  }
}

function render() {
  const L = live;
  const top = L.el.scrollTop;
  clear(L.el).appendChild(buildPage(L.data));
  L.el.scrollTop = top;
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

// ----------------------------------------------------------------------------- the library
function libraryCard(e, d) {
  const L = live;
  const file = { exists: !!e.url, url: e.url, kind: e.kind, name: e.path.split("/").pop(), path: e.path };
  const reports = reportsBlock(L.ctx, `library:${e.id}`);
  return h("div", { class: "card lib-ref lib-libcard" },
    e.url ? mediaThumb(file, { onClick: () => openFile(file, L.project, undefined, { discuss: discussFile }) }) : h("div", { class: "thumb placeholder" }, e.kind || "file"),
    h("div", { class: "row" },
      h("span", { class: "mono small" }, e.id),
      h("span", { class: "card-title truncate", title: e.path }, file.name),
      h("span", { class: "spacer" }),
      button("Edit", { small: true, kind: "small ghost", title: `Edit ${e.id}`, onClick: () => openLibraryForm(formCtx(), e.id) }),
      discussButton(L.ctx, `library:${e.id}`, `Library ${e.id}`)),
    Array.isArray(e.tags) && e.tags.length ? h("div", { class: "row wrap" }, e.tags.map((t) => pill("none", t))) : h("div", { class: "small faint" }, "no tags"),
    e.about ? h("div", { class: "small" }, e.about) : h("div", { class: "small faint" }, "nothing written about it yet"),
    facts([["cast", (e.cast || []).join(", ")], ["places", (e.locations || []).join(", ")], ["scenes", (e.scenes || []).join(", ")], ["used by", (e.used_by || []).join(", ")]]),
    e.url && (e.kind === "image" || e.kind === "video") ? h("div", { class: "row wrap" }, reviewButton(L.ctx, `library:${e.id}`, `Library ${e.id}`, { arc: e.kind === "video" })) : null,
    reports.el);
}

function librarySection(d) {
  const model = d.model;
  if (!model) return section("Library", {}, h("div", { class: "small faint" }, "The library could not be read."));
  const lib = Array.isArray(model.library) ? model.library : [];
  return section("Library", { count: lib.length },
    lib.length
      ? h("div", { class: "grid lib-refgrid" }, lib.map((e) => libraryCard(e, d)))
      : emptyState("The library is empty. Add to library on an inbox file below gives it an id, tags and words."));
}

/** The Discuss button of one reference file (its `ref` thread), or null for a file outside the project. */
function discussFile(f) {
  return f && f.exists && f.kind !== "folder" && projectPath(f.path) && live ? discussButton(live.ctx, `ref:${f.path}`, f.name || f.path) : null;
}

// ----------------------------------------------------------------------------- cast and locations
function testLine(t) {
  const state = t && (t.state === "passed" || t.state === "stale") ? t.state : "none";
  const stamp = t ? [t.date ? fmt.date(t.date) : "", t.model || ""].filter(Boolean).join(" · ") : "";
  let text;
  if (state === "passed") text = `motion test passed ${stamp}`.trim();
  else if (state === "stale") text = "test is stale (model or route changed)";
  else text = "no motion test";
  return h("div", { class: "lib-test", title: t && t.verdict ? `Verdict on that take: ${t.verdict}` : undefined },
    pill(state, text),
    state === "stale" && stamp ? h("div", { class: "small faint" }, `last passed ${stamp}${t.route ? ` · ${t.route}` : ""}`) : null);
}

function facts(pairs) {
  const rows = pairs.filter(([, v]) => v !== null && v !== undefined && v !== "");
  return rows.length ? h("dl", { class: "kv small lib-kv" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, String(v))])) : null;
}

function castCard(c, sheets) {
  const sheet = c.sheet;
  return h("div", { class: "card lib-ref" },
    sheet
      ? mediaThumb(sheet, { onClick: sheet.exists ? () => openFile(sheet, live.project, sheets, { discuss: discussFile }) : undefined })
      : h("div", { class: "thumb placeholder" }, "no sheet yet"),
    h("div", { class: "row" }, h("span", { class: "card-title truncate" }, c.name), h("span", { class: "spacer" }),
      button("Edit", { small: true, kind: "small ghost", title: `Edit ${c.name}`, onClick: () => openCastForm(formCtx(), c.name) }),
      discussButton(live.ctx, `cast:${c.name}`, c.name)),
    c.voice && c.voice.exists && c.voice.url
      ? h("audio", { src: c.voice.url, controls: true, preload: "none", title: c.voice.name })
      : h("div", { class: "small faint" }, c.voice ? "The voice file is not on disk." : "no voice clip"),
    facts([["height", c.height], ["colour", c.colour], ["LoRA", c.lora]]),
    sheet && sheet.exists ? h("div", { class: "row wrap" }, reviewButton(live.ctx, `cast:${c.name}`, `${c.name}'s sheet`)) : null,
    testLine(c.test));
}

function locationCard(l, plates) {
  const plate = l.plate;
  return h("div", { class: "card lib-ref" },
    plate
      ? mediaThumb(plate, { onClick: plate.exists ? () => openFile(plate, live.project, plates, { discuss: discussFile }) : undefined })
      : h("div", { class: "thumb placeholder" }, "no plate yet"),
    h("div", { class: "row" }, h("span", { class: "card-title truncate" }, l.name), h("span", { class: "spacer" }),
      button("Edit", { small: true, kind: "small ghost", title: `Edit ${l.name}`, onClick: () => openLocationForm(formCtx(), l.name) }),
      discussButton(live.ctx, `location:${l.name}`, l.name)),
    plate && plate.exists ? h("div", { class: "row wrap" }, reviewButton(live.ctx, `location:${l.name}`, `${l.name}'s plate`)) : null,
    testLine(l.test));
}

// ----------------------------------------------------------------------------- scenes: versions
async function decide(scene, kind, version, verdict) {
  const L = live;
  if (!L || L.busy) return;
  const project = L.project;
  const body = { scope: scene.id, kind, v: version.v, verdict };
  const ans = await whileModal(() => askVerdict(verdict, `${kind} ${version.v}`, (note) => api.review(project, note ? { ...body, note } : body)));
  if (!ans || live !== L) return;
  L.busy = true;
  toast(verdict === "approve" ? "Approved." : "Rejected.", "ok");
  try {
    await L.ctx.refreshProject();
    await refresh(true);
  } catch (e) {
    toast(errorText(e), "error");
  }
  L.busy = false;
}

function paintFiles(host, path, list) {
  const L = live;
  clear(host);
  if (!Array.isArray(list)) return host.appendChild(h("p", { class: "red small" }, list && list.error ? list.error : "The files could not be listed."));
  if (!list.length) return host.appendChild(h("div", { class: "small faint" }, "No files in this version."));
  const limit = L.showAll.has(path) ? list.length : SHOW_FIRST;
  host.appendChild(h("div", { class: "small muted lib-filecount" }, `${list.length} ${list.length === 1 ? "file" : "files"}`));
  host.appendChild(fileGrid(list.slice(0, limit), { project: L.project, discuss: discussFile }));
  if (list.length > limit) {
    host.appendChild(button(`Show all ${list.length}`, {
      small: true,
      onClick: () => {
        L.showAll.add(path);
        paintFiles(host, path, list);
      },
    }));
  }
}

function fillFiles(host, version) {
  const f = version && version.file;
  clear(host);
  if (!f || !f.exists) return host.appendChild(h("div", { class: "small faint" }, "This version's files are not on disk."));
  if (f.kind !== "folder") return host.appendChild(fileGrid([f], { project: live.project, discuss: discussFile }));
  const have = live.resolved.get(f.path);
  if (have !== undefined) return paintFiles(host, f.path, have);
  host.appendChild(h("div", { class: "muted small" }, spinner(), " Reading the folder..."));
  loadFiles(f.path).then((list) => {
    if (host.isConnected) paintFiles(host, f.path, list);
  });
}

function lookBlock(scene, kind, title) {
  const L = live;
  const block = scene[kind] || { current: null, versions: [] };
  const versions = block.versions || [];
  const host = h("div", { class: "lib-look" });

  const draw = (focusV) => {
    clear(host);
    const head = h("div", { class: "lib-look-head" }, h("span", { class: "lib-look-title" }, title));
    if (!versions.length) return add(host, head, h("div", { class: "small faint" }, "No versions yet."));
    const vChosen = chosenFor(L, scene.id, kind, block);
    const version = versions.find((x) => x.v === vChosen);
    const ordered = [...versions.filter((x) => x.v === block.current), ...versions.filter((x) => x.v !== block.current).reverse()];
    const isCurrent = version.v === block.current;
    const filesHost = h("div", { class: "lib-files" });
    add(host, 
      head,
      h("div", { class: "lib-chips", attrs: { role: "group", "aria-label": `${title} versions` } }, ordered.map((x) =>
        h("button", {
          class: `lib-vchip${x.v === vChosen ? " on" : ""}`, type: "button", dataset: { v: x.v }, attrs: { "aria-pressed": x.v === vChosen ? "true" : "false" },
          on: { click: () => { L.chosen.set(`${scene.id}|${kind}`, x.v); draw(x.v); } },
        }, x.v, pill(x.verdict || "none", x.verdict || "no verdict"), x.v === block.current ? h("span", { class: "faint small" }, "current") : null))),
      h("div", { class: "row wrap lib-look-meta" },
        h("span", { class: "small muted" }, [version.v, version.date ? fmt.date(version.date) : "", isCurrent ? "" : "not the current version"].filter(Boolean).join(" · ")),
        h("span", { class: "spacer" }),
        isCurrent && version.verdict === "pending"
          ? [
              button("Approve", { kind: "approve", small: true, onClick: () => decide(scene, kind, version, "approve") }),
              button("Reject", { kind: "reject", small: true, onClick: () => decide(scene, kind, version, "reject") }),
            ]
          : null),
      version.note ? h("div", { class: "small muted lib-note" }, version.note) : null,
      version.file && version.file.path ? h("div", { class: "mono muted small truncate", title: version.file.path }, version.file.path) : null,
      filesHost);
    fillFiles(filesHost, version);
    if (focusV) {
      const chip = [...host.querySelectorAll(".lib-vchip")].find((b) => b.dataset.v === focusV);
      if (chip) chip.focus();
    }
  };
  draw();
  return host;
}

function sceneCard(sc) {
  return h("div", { class: "card lib-scene" },
    h("div", { class: "row wrap" },
      h("span", { class: "card-title" }, sc.name || sc.id),
      h("span", { class: "mono muted small" }, sc.id)),
    KINDS.map(([kind, title]) => lookBlock(sc, kind, title)));
}

// ----------------------------------------------------------------------------- inbox
function entryNode(e) {
  const label = h("span", { class: "small" });
  const bar = h("span", { style: { width: "0%" } });
  const meter = h("div", { class: "meter lib-upmeter" }, bar);
  const node = h("div", { class: "lib-upline" }, h("span", { class: "mono small truncate", title: e.name }, e.name), label, meter);
  e.paint = () => {
    label.textContent = e.state === "waiting" ? "waiting" : e.state === "sending" ? `sending ${Math.round(e.fraction * 100)}%` : e.state === "done" ? "uploaded" : e.message || "failed";
    label.className = `small ${e.state === "failed" ? "red" : e.state === "done" ? "green" : "muted"}`;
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
  if (L.uploading) return toast("An upload is still running.", "info");
  const project = L.project;
  L.uploading = true;
  L.report = files.map((f) => ({ name: f.name, state: "waiting", fraction: 0, message: "" }));
  if (L.reportHost) paintReport(L.reportHost);
  for (let i = 0; i < files.length; i++) {
    const e = L.report[i];
    e.state = "sending";
    e.paint();
    try {
      await api.upload(project, files[i], (fraction) => {
        e.fraction = fraction;
        e.paint();
      });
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

function inboxCard(f, files, d) {
  const L = live;
  const roles = ROLES.filter((r) => r.fileKind === f.kind);
  return h("div", { class: "card lib-inbox-card" },
    f.kind === "audio" && f.url
      ? h("div", { class: "thumb placeholder lib-audiobox" }, h("audio", { src: f.url, controls: true, preload: "none" }))
      : mediaThumb(f, { onClick: f.exists ? () => openFile(f, L.project, files, { discuss: discussFile }) : undefined }),
    h("div", { class: "thumb-caption", title: f.path }, f.name),
    h("div", { class: "small faint" }, [f.kind, fmt.bytes(f.bytes)].filter(Boolean).join(" · ")),
    h("div", { class: "row wrap" },
      roles.length ? button("Use as...", { small: true, onClick: () => useAs(f, roles, d) }) : h("span", { class: "small faint" }, "view only"),
      f.exists ? button("Add to library", { small: true, onClick: () => openLibraryAdd(formCtx(), f) }) : null,
      discussFile(f)));
}

function useAs(file, roles, d) {
  const L = live;
  const project = L.project;
  const path = file.path;
  L.modals += 1;
  const listId = `lib-names-${++L.seq}`;
  const role = h("select", { class: "select" }, h("option", { value: "" }, "Choose..."), roles.map((r) => h("option", { value: r.id }, r.label)));
  const list = h("datalist", { attrs: { id: listId } });
  const name = h("input", { class: "input", type: "text", autocomplete: "off", attrs: { list: listId } });
  const nameLabel = h("label", {}, "Name");
  const info = h("div", { class: "hint" });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const chosenRole = () => roles.find((r) => r.id === role.value) || null;
  let m = null;
  const sync = () => {
    const r = chosenRole();
    if (m) m.buttons[1].disabled = !(r && name.value.trim());
    nameLabel.textContent = r ? `${r.who}'s name` : "Name";
    const pool = r ? (r.pool === "cast" ? d.cast : d.locations) : [];
    clear(list);
    for (const p of pool) list.appendChild(h("option", { value: p.name }));
    const match = r && pool.find((p) => p.name.toLowerCase() === name.value.trim().toLowerCase());
    info.textContent = !r
      ? "Pick a name from the list or type a new one."
      : match && r.has(match) ? `${match.name} already has a ${r.label.toLowerCase()}.`
      : match ? `${match.name} is already listed.` : "Pick a name from the list or type a new one.";
  };
  role.addEventListener("change", sync);
  name.addEventListener("input", sync);
  sync();

  let busy = false;
  const confirm = async () => {
    if (busy) return;
    const r = chosenRole();
    const nm = name.value.trim();
    problem.textContent = "";
    if (!r) return void (problem.textContent = "Choose what this file is for.");
    if (!nm) return void (problem.textContent = `Give the ${r.who.toLowerCase()}'s name.`);
    busy = true;
    try {
      await r.send(project, nm, path);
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
    onClose: () => {
      L.modals -= 1;
      release();
    },
  });
  sync();
  name.addEventListener("keydown", (e) => {
    if (e.key === "Enter") confirm();
  });
}

function inboxSection(d) {
  const L = live;
  const files = d.inbox || [];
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
  },
    h("span", { class: "muted" }, "Drop pictures, video or audio here"),
    button("Choose files", { onClick: () => input.click() }),
    input);
  const reportHost = h("div", { class: "lib-report" });
  L.reportHost = reportHost;
  paintReport(reportHost);
  const dismiss = L.report.length && !L.uploading
    ? button("Clear this list", { kind: "ghost", small: true, onClick: () => { L.report = []; paintReport(reportHost); dismiss.remove(); } })
    : null;
  return section("Inbox", { count: files.length },
    drop,
    reportHost,
    dismiss,
    files.length
      ? h("div", { class: "grid thumbs lib-inbox" }, files.map((f) => inboxCard(f, files, d)))
      : emptyState("The inbox is empty. Drop files above to add them."));
}

// ----------------------------------------------------------------------------- page
function buildPage(d) {
  const sheets = d.cast.map((c) => c.sheet).filter(Boolean);
  const plates = d.locations.map((l) => l.plate).filter(Boolean);
  const loose = d.loose || [];
  return h("div", { class: "lib-refs" },
    section("Cast", { count: d.cast.length, actions: [
      d.cast.some((c) => !c.sheet) ? routineButton(live.ctx, "cast-sheets", "Run the routine: cast sheets") : null,
      button("Add a cast member", { small: true, onClick: () => openCastForm(formCtx(), null) })] },
      d.cast.length
        ? h("div", { class: "grid lib-refgrid" }, d.cast.map((c) => castCard(c, sheets)))
        : emptyState("No cast yet. Put a character sheet in the inbox below and use it as a cast sheet.")),
    section("Locations", { count: d.locations.length, actions: [button("Add a location", { small: true, onClick: () => openLocationForm(formCtx(), null) })] },
      d.locations.length
        ? h("div", { class: "grid lib-refgrid" }, d.locations.map((l) => locationCard(l, plates)))
        : emptyState("No locations yet. Put a plate in the inbox below and use it as a location plate.")),
    librarySection(d),
    section("Scenes", { count: d.scenes.length },
      d.scenes.length ? h("div", { class: "col" }, d.scenes.map(sceneCard)) : emptyState("No scenes yet.")),
    inboxSection(d),
    loose.length
      ? section("Loose files", { count: loose.length },
          h("p", { class: "small muted lib-loose-note" }, "In the references folder, not named by any cast, location or version."),
          fileGrid(loose, { project: live.project, discuss: discussFile }))
      : null);
}

export default {
  async mount(el, ctx) {
    const L = {
      el, project: ctx.project, ctx, data: null, sig: "", chosen: new Map(), cache: new Map(), resolved: new Map(), showAll: new Set(),
      uploading: false, modals: 0, deferred: false, deferForce: false, refreshing: false, again: false, againForce: false,
      busy: false, report: [], reportHost: null, seq: 0,
    };
    live = L;
    // a file dropped beside the drop zone would make the browser open it and leave the app
    const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");
    L.dragGuard = (e) => { if (carriesFiles(e)) e.preventDefault(); };
    document.addEventListener("dragover", L.dragGuard);
    document.addEventListener("drop", L.dragGuard);
    el.appendChild(h("div", { class: "muted" }, spinner(), " Loading references..."));
    try {
      await refresh(true);
    } catch (e) {
      if (live === L) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },

  async update(ctx) {
    if (!live) return;
    live.ctx = ctx;
    await refresh(false);
  },

  unmount() {
    if (live && live.dragGuard) {
      document.removeEventListener("dragover", live.dragGuard);
      document.removeEventListener("drop", live.dragGuard);
    }
    live = null;
  },
};
