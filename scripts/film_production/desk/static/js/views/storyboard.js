// barsheet: the Storyboard step (#/p/<world>/f/<film>/storyboard[/<scene>[/<shot>]]). One scene of the film at a time:
// its five rungs, then its shots as boards or its beats with the shots that cover them. A shot opens in a wide dialog,
// and the route holds that shot.

import { api } from "../api.js";
import { h, add, clear, fmt, pill, button, emptyState, errorText, toast, attempt, modal, moreMenu, mediaThumb, openFile, spinner, discussButton } from "../ui.js";
import { activityButton, undoItem } from "../activity.js";
import { compareItem } from "../compare.js";
import { assumedCard } from "../assumed.js";
import { ruleVersion } from "../verdicts.js";
import { ruleItem, ruleKey, ruleThere, pageDialog } from "../keys.js";
import { openSceneForm, openSceneAdd, openShotForm, openShotAdd, openTextForm, openFlagAdd } from "../forms.js";
import { reportsBlock } from "../panels.js";
import { reviewButton } from "../runs.js";
import { routineButton, draftButton } from "../routines.js";
import { stepHref } from "../nav.js";
import { continuityBlock } from "../continuity.js";

const enc = encodeURIComponent;
/** Whether the open film's script has a version to draft scenes from. */
const hasScript = (L) => !!arr(L.ctx.data && L.ctx.data.films).find((f) => f.id === L.film && f.has_script);
// beats are drafted from the script, or with none from the story: with neither there is nothing to draft from
const hasText = (L) => !!arr(L.ctx.data && L.ctx.data.films).find((f) => f.id === L.film && (f.has_script || f.has_story));
const RUNGS = [["beats", "Beats"], ["plan", "Plan"], ["stills", "Stills"], ["previs", "Pre-vis"], ["blockout", "Blockout"]];
const FLIP_LABEL = { still: "still", plate: "plate", previs: "pre-vis", board: "board" };
const IMAGE_EXT = /\.(png|jpe?g|webp|gif)$/i;

let live = null;
// live: {el, project, ctx, data, sig, req, paintKey, shown, focusLabel, flip: Map, open: Set, busy, detail}
// A note typed in a shot's dialog and not sent, kept for this page session (leaving the view does not drop it).
const NOTE_DRAFTS = new Map(); // "<project>\n<shot id>" -> text
const draftKey = (L, shotId) => `${L.project}\n${shotId}`;
let layout = "boards"; // "boards" | "beats"; the route does not hold it, leaving the view does not reset it

// ----------------------------------------------------------------------------- small helpers
const arr = (x) => (Array.isArray(x) ? x : []);
// every link stays in the open film (live.film)
const filmOf = () => (live ? live.film : null);
const storyHref = (project, scene, shot) => `${stepHref(project, filmOf(), "storyboard", scene || null)}${scene && shot ? "/" + enc(shot) : ""}`;
const takesHref = (project, job, n) => (n !== undefined && n !== null
  ? `${stepHref(project, filmOf(), "pick", job)}/${enc(n)}`
  : stepHref(project, filmOf(), "shots", job));
const shortOf = (id) => String(id).replace(/^[^_]*_/, "");
const num = (x) => String(Number(Number(x).toFixed(2)));
const isPending = (v) => !!v && (v.pending === true || v.verdict === "pending");

function keyed(el, key) {
  el.dataset.key = key;
  return el;
}

function lensText(v) {
  if (v === null || v === undefined || v === "") return "";
  const s = String(v).trim();
  return /^\d+(\.\d+)?$/.test(s) ? `${s} mm` : s;
}

function timeText(shot) {
  const r = shot.range_s;
  const range = Array.isArray(r) && r.length === 2 && r.every((x) => Number.isFinite(x)) ? `${fmt.tc(r[0])} to ${fmt.tc(r[1])}` : "";
  const dur = Number.isFinite(shot.dur_s) ? `${num(shot.dur_s)} s` : "";
  return [range, dur].filter(Boolean).join(" · ");
}

const barsText = (b) => (Array.isArray(b) && b.length === 2 ? `bars ${b[0]}-${b[1]}` : "");

/** The film's picture shape as a CSS aspect-ratio, from the project's format; null when it is not readable. */
function filmAspect(L) {
  const a = L.ctx && L.ctx.data && L.ctx.data.format && L.ctx.data.format.aspect;
  const m = typeof a === "string" ? /^\s*(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)\s*$/.exec(a) : null;
  return m && Number(m[1]) > 0 && Number(m[2]) > 0 ? `${m[1]} / ${m[2]}` : null;
}

// ----------------------------------------------------------------------------- data
function normShot(s) {
  const p = s.pictures || {};
  return {
    ...s,
    id: String(s.id),
    short: s.short || shortOf(s.id),
    beats: arr(s.beats).filter((n) => Number.isFinite(n)),
    cast: arr(s.cast),
    notes: arr(s.notes).filter(Boolean),
    job: s.job ? { ...s.job, takes: arr(s.job.takes).filter(Boolean) } : null,
    pictures: { still: p.still || null, plate: p.plate || null, previs: arr(p.previs).filter(Boolean), board: p.board || null },
  };
}

function normalize(data) {
  const scenes = arr(data && data.scenes).filter((sc) => sc && sc.id).map((sc) => ({
    ...sc,
    id: String(sc.id),
    rungs: sc.rungs || {},
    assumed: arr(sc.assumed),
    structure: arr(sc.structure).filter(Boolean),
    beats: arr(sc.beats).filter((b) => b && Number.isFinite(b.n)).map((b) => ({ ...b, shots: arr(b.shots), tags: arr(b.tags) })),
    shots: arr(sc.shots).filter((s) => s && s.id).map(normShot),
    history: arr(sc.history).filter((s) => s && s.id).map(normShot),
  }));
  return { scenes };
}

function currentScene(L) {
  const scenes = L.data.scenes;
  return scenes.find((s) => s.id === L.ctx.params[0]) || scenes[0] || null;
}

const findShot = (scene, id) => (scene ? scene.shots.find((s) => s.id === id) || scene.history.find((s) => s.id === id) || null : null);

/** Fetch, store, and paint what changed. A newer fetch makes an older answer drop. */
async function refresh(L) {
  const mine = ++L.req;
  const raw = await api.storyboard(L.project, L.film);
  if (live !== L || mine !== L.req) return;
  L.sig = JSON.stringify(raw);
  L.data = normalize(raw);
  apply(L);
}

/** Put focus back on a control by its data-key, looked up now: a redraw replaces the node a dialog would return to. */
function refocus(L, ...keys) {
  if (live !== L) return;
  const roots = [L.detail && L.detail.top, L.el].filter(Boolean);
  for (const key of keys) {
    for (const root of roots) {
      const el = [...root.querySelectorAll("[data-key]")].find((e) => e.dataset.key === key);
      if (el) return el.focus({ preventScroll: true });
    }
  }
}

/** After any write: show what the ledger now holds. */
async function afterWrite(L) {
  try {
    await L.ctx.refreshProject();
  } catch (e) {
    toast(errorText(e), "error");
  }
  if (live !== L) return;
  try {
    await refresh(L);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

function apply(L) {
  const scene = currentScene(L);
  const want = L.ctx.params[1] || null;
  const missing = !!(scene && want && !findShot(scene, want));
  const key = [scene ? scene.id : "", L.sig, layout, missing ? want : "", hasScript(L), hasText(L)].join("|");
  if (key !== L.paintKey) {
    L.paintKey = key;
    render(L, scene, missing ? want : null);
  }
  syncDetail(L, scene, want, missing);
  syncFocus(L, scene);
}

function syncFocus(L, scene) {
  let label = "the storyboard";
  if (L.detail) label = `shot ${L.detail.shot.short} of ${L.detail.sceneId}`;
  else if (scene) label = `the storyboard of ${scene.id}`;
  if (label === L.focusLabel) return;
  L.focusLabel = label;
  L.ctx.setFocus({ view: "story", label });
}

function render(L, scene, missingShot) {
  const top = L.el.scrollTop;
  const sameScene = L.shown === (scene ? scene.id : null);
  const active = document.activeElement;
  const focusKey = active && L.el.contains(active) ? active.dataset.key : null;
  clear(L.el).appendChild(page(L, scene, missingShot));
  L.el.scrollTop = sameScene ? top : 0;
  L.shown = scene ? scene.id : null;
  if (focusKey) {
    const again = [...L.el.querySelectorAll("[data-key]")].find((e) => e.dataset.key === focusKey);
    if (again) again.focus({ preventScroll: true });
  }
}

// ----------------------------------------------------------------------------- verdicts
/** target: {scope, kind, v, seen, url, what}. Reject asks for a note, Approve takes an optional one. */
async function decide(L, target, verdict) {
  if (live !== L || L.busy) return;
  L.busy = true;
  try {
    if (!(await ruleVersion(L.project, target, verdict, target.what)) || live !== L) return;
    await afterWrite(L); // success or refusal, show what the ledger now holds
    if (!document.activeElement || document.activeElement === document.body) refocus(L, ...(target.keys || []));
  } finally {
    L.busy = false;
  }
}

function verdictButtons(L, target, keyBase) {
  return [
    keyed(ruleKey(button("Approve", { kind: "approve", small: true, onClick: () => decide(L, target, "approve") }), "approve"), `approve:${keyBase}`),
    keyed(ruleKey(button("Reject", { kind: "reject", small: true, onClick: () => decide(L, target, "reject") }), "reject"), `reject:${keyBase}`),
  ];
}

// ----------------------------------------------------------------------------- the page
function page(L, scene, missingShot) {
  if (!scene) {
    return h("div", { class: "sb" }, emptyState(hasScript(L) ? "This film has no scenes yet." : "This film has no scenes yet, and no script to draft them from."),
      h("div", { class: "row wrap" },
        hasScript(L) ? draftButton(L.ctx, "script-to-scenes", L.film, "Draft the scenes from the script", false) : null,
        button("Add a scene", { onClick: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(storyHref(L.project, sid))) })));
  }
  const empty = !scene.beats.length && !scene.shots.length && !scene.rungs.beats && !scene.rungs.plan;
  return h("div", { class: "sb" },
    head(L, scene),
    continuityBlock(L.ctx, scene, { open: L.open, film: L.film, hasText: hasScript(L) }),
    missingShot ? h("div", { class: "banner sb-missing" }, `Shot ${missingShot} is not in this scene.`) : null,
    empty
      ? h("div", { class: "sb-empty" },
          emptyState("No beats yet."),
          hasText(L)
            ? keyed(draftButton(L.ctx, "beats-from-script", scene.id, `Draft the beats from the ${hasScript(L) ? "script" : "idea"}`, false), "draft-beats")
            : keyed(button("Ask Claude to write the beats", {
                onClick: () => L.ctx.discuss(`rung:${scene.id}/beats`, `the beats of ${scene.id}`, { mode: "revise", text: `Write the purpose card and the beats list for ${scene.id}.` }),
              }), "write-beats"))
      : [layout === "beats" ? beatsBody(L, scene) : boardsBody(L, scene), historyFold(L, scene)]);
}

function head(L, scene) {
  const scenes = L.data.scenes;
  const contact = scene.contact && scene.contact.exists ? scene.contact : null;
  return h("div", { class: "sb-head" },
    scenes.length > 1
      ? h("nav", { class: "sb-scenes", attrs: { "aria-label": "Scenes" } }, scenes.map((s) =>
          keyed(h("a", { class: `sb-scene${s.id === scene.id ? " on" : ""}`, href: storyHref(L.project, s.id), attrs: s.id === scene.id ? { "aria-current": "page" } : {} }, s.name || s.id), `scene:${s.id}`)))
      : null,
    h("div", { class: "row wrap" },
      h("h2", { class: "sb-title" }, scene.name || scene.id),
      h("span", { class: "mono muted small" }, scene.id),
      h("span", { class: "muted small" }, Number.isFinite(scene.planned_s) ? `planned ${fmt.tc(scene.planned_s)}` : "no length yet"),
      scene.track ? pill("none", `track ${scene.track}`) : null,
      h("span", { class: "spacer" }),
      keyed(button("Edit scene", { small: true, onClick: () => openSceneForm(L.ctx, scene.id) }), `edit:scene:${scene.id}`),
      keyed(button("Add a flag", { small: true, onClick: () => openFlagAdd(L.ctx, `scene:${scene.id}`) }), `flag:scene:${scene.id}`),
      keyed(activityButton(L.ctx, `scene:${scene.id}`, `the scene ${scene.name || scene.id}`), `activity:scene:${scene.id}`),
      keyed(discussButton(L.ctx, `scene:${scene.id}`, `the scene ${scene.name || scene.id}`), `discuss:scene:${scene.id}`)),
    scene.purpose ? h("p", { class: "muted sb-purpose" }, scene.purpose) : null,
    h("div", { class: "sb-rungs" }, RUNGS.map(([key, label]) => rungTile(L, scene, key, label))),
    scene.plan_problem ? h("div", { class: "small faint sb-problem" }, `The plan could not be read here: ${scene.plan_problem}`) : null,
    isPending(scene.rungs.beats) ? assumedCard(L.ctx, { scope: scene.id, kind: "beats", v: scene.rungs.beats.v, seen: scene.rungs.beats.seen, items: scene.assumed, what: `the beats of ${scene.id}`, onDone: () => afterWrite(L) }) : null,
    scene.beats_problem ? h("div", { class: "small faint sb-problem" }, `The beats could not be read here: ${scene.beats_problem}`) : null,
    h("div", { class: "row wrap sb-toolbar" },
      h("div", { class: "sb-toggle", attrs: { role: "group", "aria-label": "Layout" } }, [["boards", "Boards"], ["beats", "Beats"]].map(([k, l]) =>
        keyed(h("button", {
          class: `btn small${layout === k ? " primary" : ""}`, type: "button", attrs: { "aria-pressed": layout === k ? "true" : "false" },
          on: { click: () => { if (layout !== k) { layout = k; apply(L); } } },
        }, l), `layout:${k}`))),
      h("span", { class: "spacer" }),
      scene.shots.length && !scene.shots.some((sh) => sh.job && sh.job.prompt) ? keyed(routineButton(L.ctx, "scenes-to-prompt", "Run the routine: scenes to prompt"), "routine-prompt") : null,
      keyed(button("Add a shot", { small: true, onClick: () => openShotAdd(L.ctx, scene.id) }), "add-shot"),
      keyed(button("Add a scene", { small: true, kind: "ghost small", onClick: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(storyHref(L.project, sid))) }), "add-scene"),
      contact ? keyed(button("Contact sheet", { small: true, onClick: () => openFile(contact, L.project) }), "contact") : null));
}

function rungTile(L, scene, key, label) {
  const v = scene.rungs[key];
  const discuss = keyed(discussButton(L.ctx, `rung:${scene.id}/${key}`, `the ${label.toLowerCase()} of ${scene.id}`), `discuss:rung:${key}`);
  const activity = keyed(activityButton(L.ctx, `rung:${scene.id}/${key}`, `the ${label.toLowerCase()} of ${scene.id}`), `activity:rung:${key}`);
  const writable = key === "beats" || key === "plan";
  const write = writable
    ? keyed(button(v ? "Write a new version" : `Write the ${label.toLowerCase()}`, { small: true, onClick: () => openTextForm(L.ctx, scene.id, key, { textUrl: v && v.file ? v.file.text_url : null, version: v ? `${label.toLowerCase()} ${v.v}` : null }) }), `write:${key}`)
    : null;
  if (!v) {
    return h("div", { class: "sb-rung none" },
      h("span", { class: "sb-rung-name" }, label),
      pill("none", "not yet"),
      h("div", { class: "row wrap sb-rung-actions" },
        key === "plan" && (scene.beats.length || scene.rungs.beats)
          ? keyed(draftButton(L.ctx, "plan-from-beats", scene.id, "Draft the plan"), "draft-plan")
          : null,
        write, activity, discuss));
  }
  const pending = isPending(v);
  const state = pending ? "pending" : v.verdict || "none";
  const text = pending ? "waiting on you" : v.verdict || "no verdict";
  const file = v.file || null;
  const inner = [
    h("span", { class: "sb-rung-name" }, label),
    h("span", { class: "row wrap sb-rung-line" }, h("span", { class: "mono small" }, v.v || ""), pill(state, text)),
    v.date ? h("span", { class: "small muted" }, fmt.date(v.date)) : null,
    v.note ? h("span", { class: "small faint sb-clamp2" }, v.note) : null,
    file && !file.exists ? h("span", { class: "small faint" }, "file not on disk") : null,
  ];
  const tile = h("div", { class: `sb-rung ${state}` },
    file && file.exists
      ? keyed(h("button", { class: "sb-rung-main", type: "button", title: `Open ${label.toLowerCase()} ${v.v || ""}`.trim(), on: { click: () => openFile(file, L.project) } }, inner), `rung:${key}`)
      : h("div", { class: "sb-rung-main" }, inner),
    h("div", { class: "row wrap sb-rung-actions" },
      pending ? verdictButtons(L, { scope: scene.id, kind: key, v: v.v, seen: v.seen, url: file && file.text_url, what: `${label.toLowerCase()} ${v.v}`, keys: [`rung:${key}`] }, `${scene.id}:${key}`) : null,
      write,
      activity,
      discuss,
      writable ? moreMenu(`the ${label.toLowerCase()} of ${scene.id}`, [
        compareItem(L.ctx, { scope: scene.id, kind: key, what: `the ${label.toLowerCase()} of ${scene.id}`, count: v.count }),
        undoItem(L.ctx, `rung:${scene.id}/${key}`, `the ${label.toLowerCase()} of ${scene.id}`),
      ]) : null,
      file && file.exists && ["stills", "previs", "blockout"].includes(key)
        ? reviewButton(L.ctx, `rung:${scene.id}/${key}`, `the ${label.toLowerCase()} of ${scene.id}`).map((b) => keyed(b, `review:rung:${key}`))
        : null));
  return pending ? ruleItem(tile, `${scene.id}:${key}:${v.v}`, `${label} ${v.v}`) : tile;
}

// ----------------------------------------------------------------------------- structure grouping
const firstBeat = (shot) => (shot.beats.length ? Math.min(...shot.beats) : null);

function holds(block, n) {
  const r = block.beats;
  return n !== null && Array.isArray(r) && r.length === 2 && n >= r[0] && n <= r[1];
}

/** Items under the structure heading that holds their number; the rest last. Without a structure: one group, no heading. */
function placeIn(scene, items, numOf) {
  if (!scene.structure.length) return items.length ? [{ block: null, other: false, items }] : [];
  const groups = scene.structure.map((block) => ({ block, other: false, items: [] }));
  const rest = { block: null, other: true, items: [] };
  for (const item of items) {
    const g = groups.find((x) => holds(x.block, numOf(item)));
    (g || rest).items.push(item);
  }
  return [...groups, rest].filter((g) => g.items.length);
}

function groupHead(g) {
  if (g.other) return h("h3", { class: "sb-group-head" }, "Not under a structure heading");
  if (!g.block) return null;
  const b = g.block;
  return h("h3", { class: "sb-group-head" },
    h("span", { class: "mono" }, b.id || ""), " ", b.title || "",
    [b.part || "", barsText(b.bars)].filter(Boolean).map((t) => h("span", { class: "muted" }, ` · ${t}`)));
}

// ----------------------------------------------------------------------------- boards
function beatsText(scene, shot) {
  return shot.beats
    .map((n) => {
      const b = scene.beats.find((x) => x.n === n);
      return b && b.text ? `${n}. ${b.text}` : "";
    })
    .filter(Boolean)
    .join(" ");
}

function groupsOf(shot) {
  const p = shot.pictures;
  const out = [];
  if (p.still) out.push({ key: "still", file: p.still });
  if (p.plate) out.push({ key: "plate", file: p.plate });
  if (p.previs.length) out.push({ key: "previs", file: p.previs[0] });
  if (p.board && p.board.file) out.push({ key: "board", file: p.board.file });
  return out;
}

/** Every picture of a shot, in showing order, with its name. */
function allPictures(shot) {
  const p = shot.pictures;
  const out = [];
  if (p.still) out.push({ label: "still", file: p.still });
  if (p.plate) out.push({ label: "plate", file: p.plate });
  p.previs.forEach((f, i) => out.push({ label: p.previs.length > 1 ? `pre-vis ${i + 1}` : "pre-vis", file: f }));
  if (p.board && p.board.file) out.push({ label: p.board.v ? `board ${p.board.v}` : "board", file: p.board.file });
  return out;
}

function paintPicture(L, host, shot, focusKey) {
  clear(host);
  const gs = groupsOf(shot);
  const aspect = filmAspect(L);
  if (!gs.length) {
    return add(host, h("div", { class: "thumb placeholder sb-nopic", style: aspect ? { aspectRatio: aspect } : {} }, "no picture yet"));
  }
  const chosen = gs.find((g) => g.key === L.flip.get(shot.id)) || gs[0];
  const siblings = allPictures(shot).map((p) => p.file);
  const thumb = mediaThumb(chosen.file);
  if (aspect) thumb.style.aspectRatio = aspect;
  // a picture that can be opened is a button: Enter and Space open it as a click does
  add(host, chosen.file.exists
    ? h("button", {
        class: "sb-picbtn", type: "button", title: `Open the picture of ${shot.short}`, attrs: { "aria-label": `Open the picture of ${shot.short}` },
        on: { click: () => openFile(chosen.file, L.project, siblings) },
      }, thumb)
    : thumb);
  if (gs.length > 1) {
    add(host, h("div", { class: "sb-flip", attrs: { role: "group", "aria-label": `Pictures of ${shot.short}` } }, gs.map((g) =>
      h("button", {
        class: `sb-flipbtn${g === chosen ? " on" : ""}`, type: "button", dataset: { k: g.key }, attrs: { "aria-pressed": g === chosen ? "true" : "false" },
        on: { click: () => { L.flip.set(shot.id, g.key); paintPicture(L, host, shot, g.key); } },
      }, FLIP_LABEL[g.key]))));
    if (focusKey) {
      const again = [...host.querySelectorAll(".sb-flipbtn")].find((b) => b.dataset.k === focusKey);
      if (again) again.focus({ preventScroll: true });
    }
  }
}

function jobChip(L, shot) {
  const job = shot.job;
  if (!job) return h("span", { class: "small faint" }, "no job yet");
  return h("a", { class: "sb-job", href: takesHref(L.project, job.id), title: job.on_ladder === false ? `${job.id}: off the ladder` : `${job.id}: open in Shots` },
    h("span", { class: "mono" }, job.id),
    job.takes.length
      ? h("span", { class: "sb-dots" }, job.takes.map((t) => h("span", { class: `dot ${t.verdict === "approved" || t.verdict === "rejected" || t.verdict === "pending" ? t.verdict : ""}`.trim(), title: `take ${t.n}: ${t.verdict || "no verdict"}` })))
      : h("span", { class: "small faint" }, "no takes"));
}

function shotCard(L, scene, shot, withJob) {
  const href = storyHref(L.project, scene.id, shot.id);
  const waiting = isPending(shot.pictures.board);
  const pic = h("div", { class: "sb-pic" });
  paintPicture(L, pic, shot);
  const meta = [shot.size, lensText(shot.lens), shot.height].filter(Boolean).join(" · ");
  const time = timeText(shot);
  const bars = barsText(shot.bars);
  const beats = beatsText(scene, shot);
  const notes = shot.notes.length;
  const link = keyed(h("a", { class: "sb-short mono", href, title: shot.id }, shot.short), `shot:${shot.id}`);
  const card = h("div", {
    class: `card sb-card${waiting ? " sb-wait" : ""}`,
    on: { click: (e) => { if (!e.target.closest("a, button, .thumb, summary")) L.ctx.navigate(href); } },
  },
    pic,
    h("div", { class: "row wrap sb-card-top" },
      waiting ? ruleThere(link) : link,
      waiting ? pill("pending", "board waiting") : null,
      h("span", { class: "spacer" }),
      notes ? h("span", { class: "small muted" }, `${notes} ${notes === 1 ? "note" : "notes"}`) : null,
      keyed(discussButton(L.ctx, `shot:${shot.id}`, `shot ${shot.short} of ${scene.id}`), `discuss:shot:${shot.id}`)),
    time || bars ? h("div", { class: "small sb-time" }, [time, bars].filter(Boolean).join(" · ")) : null,
    meta ? h("div", { class: "small muted" }, meta) : null,
    shot.move ? h("div", { class: "small muted" }, shot.move) : null,
    beats ? h("div", { class: "small faint sb-clamp3", title: beats }, beats) : null,
    withJob ? h("div", { class: "sb-card-foot" }, jobChip(L, shot)) : null);
  return waiting ? ruleItem(card, `card:${shot.id}`, `The board of ${shot.short}`) : card;
}

function boardsBody(L, scene) {
  if (!scene.shots.length) return emptyState("No shots in the plan yet.");
  return h("div", { class: "sb-groups" }, placeIn(scene, scene.shots, firstBeat).map((g) =>
    h("div", { class: "sb-group" },
      groupHead(g),
      h("div", { class: "grid sb-cards" }, g.items.map((s) => shotCard(L, scene, s, true))))));
}

function historyFold(L, scene) {
  const n = scene.history.length;
  if (!n) return null;
  const key = `history:${scene.id}`;
  return h("details", { class: "sb-fold", open: L.open.has(key), on: { toggle: (e) => { if (e.currentTarget.open) L.open.add(key); else L.open.delete(key); } } },
    h("summary", { dataset: { key: `fold:${key}` } }, `${n} earlier ${n === 1 ? "shot" : "shots"}`),
    h("div", { class: "grid sb-cards" }, scene.history.map((s) => shotCard(L, scene, s, false))));
}

// ----------------------------------------------------------------------------- beats
function beatRow(L, scene, b) {
  const chips = b.shots.map((id) => {
    const s = findShot(scene, id);
    return s
      ? keyed(h("a", { class: "btn small sb-shotlink", href: storyHref(L.project, scene.id, s.id), title: s.id }, s.short), `beatshot:${b.n}:${s.id}`)
      : h("span", { class: "small faint mono", title: id }, shortOf(id));
  });
  return h("div", { class: "sb-beat" },
    h("span", { class: "sb-beat-n mono muted" }, b.n),
    h("div", { class: "sb-beat-text" },
      b.text || "",
      b.tags.length ? h("div", { class: "sb-tags" }, b.tags.map((t) => h("span", { class: "sb-tag" }, t))) : null),
    h("div", { class: "row wrap sb-beat-shots" }, chips.length ? chips : h("span", { class: "small amber" }, "no shot")));
}

function beatsBody(L, scene) {
  if (!scene.beats.length) return emptyState("No beats listed for this scene.");
  return h("div", { class: "sb-groups" }, placeIn(scene, scene.beats, (b) => b.n).map((g) =>
    h("div", { class: "sb-group" }, groupHead(g), h("div", { class: "sb-beats" }, g.items.map((b) => beatRow(L, scene, b))))));
}

// ----------------------------------------------------------------------------- shot detail
function routeShot() {
  let parts;
  try {
    parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  } catch {
    return null;
  }
  return parts[0] === "p" && parts[2] === "f" && parts[4] === "storyboard" ? parts[6] || null : null;
}

function syncDetail(L, scene, want, missing) {
  const d = L.detail;
  // an open dialog for this shot stays, even when a refresh no longer lists the shot: the typed note is not lost
  if (d && scene && d.shotId === want && d.sceneId === scene.id) return paintDetail(L, d);
  if (!scene || !want || missing) {
    if (d) {
      d.quiet = true;
      d.modal.close();
    }
    return;
  }
  if (d) {
    d.quiet = true;
    d.modal.close();
  }
  openDetail(L, scene, findShot(scene, want));
}

function block(title, ...children) {
  return h("div", { class: "sb-block" }, h("h3", { class: "sb-h" }, title), children);
}

function openDetail(L, scene, shot) {
  const d = { shotId: shot.id, sceneId: scene.id, shot, gone: false, sig: "", busy: false, quiet: false, modal: null };
  d.top = h("div", { class: "sb-detail" });
  d.notes = h("div", { class: "sb-notes" });
  const composer = buildComposer(L, d);
  // the shell closes this dialog (as the director's Close does) before the dock takes focus
  const thread = `shot:${shot.id}`;
  const shotLabel = () => `shot ${d.shot.short} of ${d.sceneId}`;
  const claude = h("div", { class: "row wrap sb-claude" },
    keyed(button("Edit shot", { small: true, onClick: () => openShotForm(L.ctx, d.sceneId, d.shotId, () => d.modal.close()) }), "edit-shot"),
    activityButton(L.ctx, thread, shotLabel()),
    discussButton(L.ctx, thread, shotLabel()),
    reviewButton(L.ctx, thread, `the board of ${shotLabel()}`),
    button("Ask Claude to change this shot", {
      onClick: () => L.ctx.discuss(thread, shotLabel(), { mode: "revise", text: `Change shot ${d.shot.short} of ${d.sceneId}: ` }),
    }),
    button("Ask Claude what this shot needs", {
      onClick: () => L.ctx.discuss(thread, shotLabel(), { mode: "review", text: `List what shot ${d.shot.short} of ${d.sceneId} still needs before its take: facts only.` }),
    }));
  L.detail = d;
  paintDetail(L, d);
  d.modal = modal({
    title: `${shot.short} · ${scene.name || scene.id}`,
    wide: true,
    body: [d.top, reportsBlock(L.ctx, `shot:${shot.id}`).el, block("Notes", d.notes, composer), claude],
    onClose: () => {
      if (L.detail === d) L.detail = null;
      // an unsent note is kept, and the director is told where it is
      if (d.area && d.area.value.trim()) {
        NOTE_DRAFTS.set(draftKey(L, d.shotId), d.area.value);
        toast(`Your note on ${d.shot.short} is not added yet. It is kept in the note box for when you open the shot again.`, "info");
      }
      if (live !== L) return;
      refocus(L, `shot:${d.shotId}`);
      // closed by the director (the route still holds this shot): return to the scene. Closed by a route change: stay.
      if (!d.quiet && routeShot() === d.shotId) L.ctx.navigate(storyHref(L.project, d.sceneId));
      syncFocus(L, currentScene(L));
    },
  });
  pageDialog(d.modal.el);
  // modal() puts the cursor in the first text box, at the foot of a long dialog: start at the top instead
  const body = d.modal.el.querySelector(".modal-body");
  const close = d.modal.el.querySelector(".modal-head .btn");
  if (close) close.focus({ preventScroll: true });
  if (body) body.scrollTop = 0;
}

function buildComposer(L, d) {
  const area = h("textarea", { class: "textarea", rows: 3, attrs: { "aria-label": "Add a note" } });
  d.area = area;
  area.value = NOTE_DRAFTS.get(draftKey(L, d.shotId)) || "";
  const send = button("Add note", { kind: "primary", small: true, onClick: () => submit() });
  const sync = () => { send.disabled = d.busy || !area.value.trim(); };
  area.addEventListener("input", () => {
    if (area.value) NOTE_DRAFTS.set(draftKey(L, d.shotId), area.value);
    else NOTE_DRAFTS.delete(draftKey(L, d.shotId));
    sync();
  });
  const submit = async () => {
    const text = area.value.trim();
    if (!text || d.busy || live !== L) return;
    d.busy = true;
    sync();
    const project = L.project;
    const done = await attempt(() => api.note(project, { scope: d.shotId, text }), "Note added.");
    d.busy = false;
    if (done) {
      // text typed while the call was out stays
      if ((NOTE_DRAFTS.get(draftKey(L, d.shotId)) || "").trim() === text) {
        NOTE_DRAFTS.delete(draftKey(L, d.shotId));
        area.value = "";
      }
      if (live === L) await afterWrite(L);
    }
    sync();
  };
  sync();
  return h("div", { class: "field sb-composer" }, h("label", {}, "Add a note"), area, h("div", { class: "row" }, send));
}

function paintDetail(L, d) {
  const scene = L.data.scenes.find((s) => s.id === d.sceneId) || null;
  const fresh = findShot(scene, d.shotId);
  d.gone = !fresh;
  if (fresh) d.shot = fresh;
  const sig = JSON.stringify([d.shot, d.gone, scene ? scene.beats : null]);
  if (sig === d.sig) return;
  d.sig = sig;
  const shot = d.shot;
  const active = document.activeElement;
  const focusKey = active && d.top.contains(active) ? active.dataset.key : null;
  clear(d.top);
  add(d.top,
    d.gone ? h("p", { class: "small faint" }, "This shot is no longer in the scene's data. What is shown is its last copy.") : null,
    picturesBlock(L, shot),
    fieldsBlock(shot),
    beatsBlock(scene, shot),
    jobBlock(L, shot),
    boardBlock(L, d, shot));
  clear(d.notes);
  add(d.notes, notesList(shot));
  if (focusKey) {
    const again = [...d.top.querySelectorAll("[data-key]")].find((e) => e.dataset.key === focusKey);
    if (again) again.focus({ preventScroll: true });
  }
}

function picturesBlock(L, shot) {
  const pics = allPictures(shot);
  const files = pics.map((p) => p.file);
  return block("Pictures",
    pics.length
      ? h("div", { class: "sb-pics" }, pics.map((p, i) =>
          h("figure", { class: "sb-fig" },
            mediaThumb(p.file, { onClick: p.file.exists ? () => openFile(p.file, L.project, files) : undefined }),
            h("figcaption", { class: "row sb-figcap" },
              h("span", { class: "small muted truncate", title: p.file.path || "" }, `${p.label} · ${p.file.name || ""}`),
              h("span", { class: "spacer" }),
              p.file.exists ? keyed(button("Larger", { kind: "ghost", small: true, onClick: () => openFile(p.file, L.project, files) }), `larger:${i}`) : null))))
      : h("p", { class: "small faint" }, "No picture yet."));
}

function fieldsBlock(shot) {
  const rows = [
    ["Time", timeText(shot)],
    ["Bars", barsText(shot.bars)],
    ["Beats", shot.beats.join(", ")],
    ["Size", shot.size],
    ["Lens", lensText(shot.lens)],
    ["Height", shot.height],
    ["Move", shot.move],
    ["Intent", shot.intent],
    ["Cut out", shot.cut_out],
    ["Place", shot.location],
    ["Cast", shot.cast.join(", ")],
    ["Action", shot.action],
  ].filter(([, v]) => v !== null && v !== undefined && v !== "");
  return block("Shot",
    rows.length ? h("dl", { class: "kv sb-kv" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, String(v))])) : h("p", { class: "small faint" }, "Nothing recorded for this shot yet."));
}

function beatsBlock(scene, shot) {
  if (!shot.beats.length) return null;
  return block("Beats",
    shot.beats.map((n) => {
      const b = scene ? scene.beats.find((x) => x.n === n) : null;
      return b
        ? h("p", { class: "sb-beat-full" }, `${n}. ${b.text || ""}`, b.tags.length ? h("span", { class: "sb-tags" }, b.tags.map((t) => h("span", { class: "sb-tag" }, t))) : null)
        : h("p", { class: "small faint" }, `${n}. (not in the beats list)`);
    }));
}

function jobBlock(L, shot) {
  const job = shot.job;
  if (!job) return block("Job", h("p", { class: "small faint" }, "No job covers this shot yet."));
  return block("Job",
    h("div", { class: "row wrap" },
      h("a", { class: "sb-job", href: takesHref(L.project, job.id), title: `${job.id}: open in Shots` }, h("span", { class: "mono" }, job.id)),
      job.on_ladder === false ? pill("history", "off the ladder") : null,
      job.prompt ? h("span", { class: "small nowrap" }, `prompt ${job.prompt.v || ""} `, pill(job.prompt.verdict || "none", job.prompt.verdict || "no verdict")) : h("span", { class: "small faint" }, "no prompt yet")),
    job.takes.length
      ? h("div", { class: "row wrap sb-takes" }, job.takes.map((t) =>
          h("a", { class: "sb-take small", href: takesHref(L.project, job.id, t.n), title: `take ${t.n}: ${t.verdict || "no verdict"}` },
            h("span", { class: `dot ${t.verdict === "approved" || t.verdict === "rejected" || t.verdict === "pending" ? t.verdict : ""}`.trim() }), `take ${t.n}`)))
      : h("p", { class: "small faint" }, "No takes yet."));
}

function boardBlock(L, d, shot) {
  const b = shot.pictures.board;
  const attach = keyed(button("Attach a board picture", { small: true, onClick: () => attachDialog(L, d) }), "attach");
  if (!b) return block("Board", h("p", { class: "small faint" }, "No board picture attached yet."), h("div", { class: "row" }, attach));
  const pending = isPending(b);
  const box = block("Board",
    h("div", { class: "row wrap" },
      h("span", { class: "mono small" }, b.v || ""),
      pill(pending ? "pending" : b.verdict || "none", pending ? "waiting on you" : b.verdict || "no verdict"),
      b.date ? h("span", { class: "small muted" }, fmt.date(b.date)) : null),
    b.note ? h("p", { class: "small muted" }, b.note) : null,
    h("div", { class: "row wrap" },
      pending ? verdictButtons(L, { scope: shot.id, kind: "board", v: b.v, seen: b.seen, what: `the board ${b.v} of ${shot.short}`, keys: ["attach"] }, `board:${shot.id}`) : null,
      attach));
  return pending ? ruleItem(box, `board:${shot.id}:${b.v}`, `Board ${b.v} of ${shot.short}`) : box;
}

function notesList(shot) {
  if (!shot.notes.length) return h("p", { class: "small faint" }, "No notes on this shot yet.");
  const ordered = shot.notes.map((n, i) => ({ n, i })).sort((a, b) => String(b.n.date || "").localeCompare(String(a.n.date || "")) || b.i - a.i);
  return h("div", { class: "col sb-notelist" }, ordered.map(({ n }) =>
    h("div", { class: "sb-note" },
      h("div", { class: "sb-note-text" }, n.text || ""),
      h("div", { class: "small faint" }, [n.by || "", n.date ? fmt.datetime(n.date) : "", Number.isFinite(n.t) ? `at ${fmt.tc(n.t)}` : ""].filter(Boolean).join(" · ")))));
}

// ----------------------------------------------------------------------------- attach a board picture
function attachDialog(L, d) {
  const project = L.project;
  const shot = d.shot;
  let closed = false;
  let busy = false;
  let uploading = false;
  let chosen = null; // the chosen file's path
  let items = null; // the inbox pictures; null while loading
  let m = null;
  const list = h("div", { class: "sb-pick" });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const status = h("div", { class: "small muted", attrs: { role: "status" } });
  const input = h("input", {
    type: "file", accept: "image/*,.png,.jpg,.jpeg,.webp,.gif", class: "sb-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
    on: { change: () => { const f = input.files && input.files[0]; input.value = ""; if (f) send(f); } },
  });
  const sync = () => { if (m) m.buttons[1].disabled = !chosen || busy || uploading; };
  const paint = (focusIndex) => {
    clear(list);
    if (items === null) return add(list, h("div", { class: "muted small" }, spinner(), " Reading the inbox..."));
    if (!items.length) return add(list, h("div", { class: "small faint" }, "No pictures in the inbox yet. Send one below."));
    items.forEach((f, i) => add(list, h("button", {
      class: `sb-pickitem${chosen === f.path ? " on" : ""}`, type: "button", title: f.path, attrs: { "aria-pressed": chosen === f.path ? "true" : "false" },
      on: { click: () => { chosen = chosen === f.path ? null : f.path; sync(); paint(i); } },
    }, mediaThumb(f), h("span", { class: "thumb-caption" }, f.name))));
    if (focusIndex !== undefined && list.children[focusIndex]) list.children[focusIndex].focus({ preventScroll: true });
  };
  const send = async (file) => {
    if (uploading || busy) return;
    problem.textContent = "";
    if (!IMAGE_EXT.test(file.name)) {
      problem.textContent = "Choose a picture file: png, jpg, webp or gif.";
      return;
    }
    uploading = true;
    sync();
    status.textContent = `Sending ${file.name}...`;
    try {
      const res = await api.upload(project, file, (fraction) => {
        if (!closed) status.textContent = `Sending ${file.name}: ${Math.round(fraction * 100)}%`;
      });
      if (closed) return;
      const f = res && res.file;
      if (f && f.path) {
        items = [f, ...(items || []).filter((x) => x.path !== f.path)];
        chosen = f.path;
      }
      status.textContent = "";
    } catch (e) {
      if (!closed) {
        problem.textContent = errorText(e);
        status.textContent = "";
      }
    } finally {
      uploading = false;
      if (!closed) {
        sync();
        paint();
      }
    }
  };
  const go = async (close) => {
    if (!chosen || busy || uploading) return;
    busy = true;
    sync();
    problem.textContent = "";
    try {
      await api.boardAdd(project, { shot: shot.id, file: chosen });
    } catch (e) {
      busy = false;
      if (!closed) {
        problem.textContent = errorText(e);
        sync();
      }
      return;
    }
    close();
    toast("Board picture attached.", "ok");
    if (live === L) await afterWrite(L);
  };
  m = modal({
    title: `Board picture for ${shot.short}`,
    body: [
      h("p", { class: "small muted" }, "Choose a picture from the project's inbox, or send a new one. A new picture goes to the inbox first."),
      list,
      h("div", { class: "row wrap" }, button("Send a picture", { small: true, onClick: () => input.click() }), input),
      status,
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Attach", kind: "primary", onClick: (close) => go(close) }],
    onClose: () => {
      closed = true;
      refocus(L, "attach");
    },
  });
  sync();
  paint();
  api.refs(project).then(
    (r) => {
      if (closed) return;
      const found = arr(r && r.inbox).filter((f) => f && f.kind === "image" && f.exists);
      const sent = (items || []).filter((x) => !found.some((f) => f.path === x.path));
      items = [...sent, ...found];
      paint();
    },
    (e) => {
      if (closed) return;
      items = items || [];
      problem.textContent = errorText(e);
      paint();
    });
}

// ----------------------------------------------------------------------------- the view
export default {
  async mount(el, ctx) {
    const L = {
      el, project: ctx.project, film: ctx.film, ctx, data: null, sig: "", req: 0, paintKey: null, shown: null, focusLabel: null,
      flip: new Map(), open: new Set(), busy: false, detail: null,
    };
    live = L;
    el.appendChild(h("div", { class: "muted" }, spinner(), " Loading the storyboard..."));
    try {
      await refresh(L);
    } catch (e) {
      if (live === L) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },

  async update(ctx) {
    const L = live;
    if (!L || ctx.project !== L.project) return;
    L.ctx = ctx;
    if (L.data) apply(L); // a route change shows at once from what is held; the refetch updates it after
    await refresh(L);
  },

  unmount() {
    const L = live;
    live = null;
    if (L && L.detail) {
      L.detail.quiet = true;
      L.detail.modal.close();
    }
  },
};
