// barsheet: the Cut step (#/p/<world>/f/<film>/cut[/<scene>]): one scene of the film at a time. The picture as the takes,
// the guide and the animatic give it plays at the left; beside it stands the cut of the film that is in use, with its form, and
// under that what is chosen: the scene, or the take, the shot or the sound pressed on the lanes under both, each with its own
// form and its own presses. The bar is the cut's: its presses are the same ones whatever is chosen. Nothing is rendered here.
//
// The engine: one clock drives everything. While playing, t = t0 + (performance.now() - p0) / 1000 * rate, read in
// requestAnimationFrame; no media element ever moves the clock. The picture is a list of segments built from the chosen
// source. Two <video> elements take turns: the shown one is nudged to the clock only when it is off by more than
// DRIFT_S, the other loads and parks on the next segment so the cut is a swap. Each sound entry is an <audio> element
// routed through its own GainNode in one AudioContext, made on the first Play (a user gesture).

import { ai } from "../models.js";
import { api } from "../api.js";
import { stepHref } from "../nav.js";
import { h, add, clear, fmt, button, emptyState, spinner, toast, attempt, promptDialog, errorText, isTyping } from "../ui.js";
import { act, face } from "../icons.js";
import { watchForms } from "./film.js";
import { titleOf } from "../names.js";
import { cutWatch } from "../cutwatch.js";
import { trimmer } from "../trimmer.js";
import { waveFor, drawWave } from "../wave.js";
import { stopReading } from "../speech.js";
import { SPEEDS, ZOOM_STEP, WAVE_MAX_BYTES, SOURCES, round, hashTo, overlayOpen, normalize } from "../cutdata.js";
import { buildSegments, clockNow, unload, sync, reconcileLines, dropLines, reconcileOwn, play, halt, pause, seek, toggle, frameStep, barStep, setRate, setSource, readLengths, setText, paint, reflect, announceFocus, destroyRec, reconcileAudio } from "../cutplay.js";
import { select, renderTrim, saveTrim, chosen, pieceOf, renderFacts, formsChanged, arrange } from "../cutfacts.js";
import { renderCuts, renderBar, findPreview, filmWords } from "../cutbar.js";
import { fitZoom, zoomBy, renderRows, cancelDrag, loadInbox, renderSound } from "../cutlanes.js";

export let T = null; // the mounted view's state; null while unmounted

function newState(el, ctx) {
  const mkVideo = () => {
    const v = h("video", { class: "tl-video", preload: "auto", playsInline: true, muted: true });
    v._url = null;
    v._failed = false;
    v._fixAt = 0;
    return v;
  };
  return {
    trim: { draw() {}, cursor() {}, here() {}, flush() {}, busy: () => false }, trimSig: "null", // the trimmer, once the page is built
    root: el, ctx, project: ctx.project, film: ctx.film, D: null, seq: 0, built: false, dead: false,
    lens: new Map(), source: "cut", zoom: null, selected: null, holds: new Map(), drag: null, rowsPending: false,
    focusKey: null, uploading: false, report: [], inbox: null, inboxSeq: 0, kindSeq: 0,
    els: {},
    eng: {
      playing: false, t: 0, t0: 0, p0: 0, rate: 1, raf: 0, segs: [], mediaSig: "", cur: 0,
      vids: [mkVideo(), mkVideo()], imgUrl: null, imgFailed: false, ownSound: true, actx: null, audio: new Map(),
      own: new Map(), look: null, lines: new Map(), read: new Set(), readLines: true,
      nowText: "", msg: "", msgRed: false,
    },
  };
}

async function load(mine, scene) {
  const seq = ++mine.seq;
  const raw = await api.timeline(mine.project, scene || undefined, mine.film);
  if (T !== mine || seq !== mine.seq) return; // the director has moved on: drop it
  if (raw && raw.scene === null) noScene(mine, raw.parked);
  else apply(mine, normalize(raw));
}

/** A film with no scene, one whose last scene was just removed included: there is nothing to cut, and the way on. */
function noScene(mine, parked) {
  if (mine.D) resetForScene(mine);
  mine.D = null;
  mine.built = false; // the first scene builds the page
  add(clear(mine.root),
    h("div", { class: "col-p" }, emptyState(parked ? "Every scene of this film is parked, so there is nothing to cut. Put one back in the film on its page." : "This film has no scenes yet, so there is nothing to cut."), h("p", {}, h("a", { class: "btn", href: stepHref(mine.project, mine.film, "storyboard") }, face(act("open_storyboard"))))));
  renderBar(mine);
}

function resetForScene(mine) {
  const E = mine.eng;
  E.playing = false;
  if (E.raf) cancelAnimationFrame(E.raf);
  E.raf = 0;
  E.t = 0;
  for (const v of E.vids) unload(v);
  E.cur = 0;
  E.imgUrl = null;
  E.imgFailed = false;
  for (const rec of E.audio.values()) destroyRec(rec);
  E.audio.clear();
  for (const own of E.own.values()) destroyRec(own);
  E.own.clear();
  dropLines(E);
  E.look = null;
  mine.trim.draw(null);
  mine.selected = null;
  mine.holds.clear();
  if (mine.drag) mine.drag.cleanup();
  mine.drag = null;
  mine.zoom = null;
  mine.focusKey = null;
  if (mine.els.lanes) mine.els.lanes.scrollLeft = 0;
}

function apply(mine, D) {
  const sceneChanged = !mine.D || mine.D.scene.id !== D.scene.id;
  if (mine.D && sceneChanged) resetForScene(mine);
  mine.D = D;
  if (!mine.built) build(mine);
  else mine.watch.reload();
  const E = mine.eng;
  E.t = Math.min(E.t, D.length);
  if (E.playing && !(D.length > 0)) halt(mine, 0);

  const segs = buildSegments(D, mine.source, mine.lens);
  readLengths(mine);
  const sig = JSON.stringify(segs);
  if (sig !== E.mediaSig) {
    // the media changed: a file that failed before gets one more try
    for (const v of E.vids) if (v._failed) v._url = null;
    if (E.imgFailed) E.imgUrl = null;
  }
  E.segs = segs;
  E.mediaSig = sig;
  reconcileAudio(mine);
  reconcileOwn(mine);
  reconcileLines(mine);
  if (!chosen(mine)) mine.selected = null;

  renderHead(mine);
  renderCuts(mine);
  if (mine.zoom === null) fitZoom(mine);
  renderRows(mine);
  renderSound(mine);
  renderFacts(mine);
  renderBar(mine);
  renderTrim(mine);
  // playing: the next frame applies any change without a stop; paused: park everything now
  if (!E.playing) sync(mine, true);
  paint(mine);
  reflect(mine);
  if (sceneChanged) {
    announceFocus(mine);
    const open = !mine.goTo && D.shots.find((s) => s.shot === mine.ctx.place.shot); // the shot that was chosen on another page of the scene
    if (open) { select(mine, `shot:${open.id}`); seek(mine, open.start); }
  }
  if (mine.goTo && mine.goTo.sid === D.scene.id) goToMoment(mine, D.scene.id, mine.goTo.t);
}

/** Put the player at a moment of a scene of this film; another scene is opened first (apply comes back here). */
function goToMoment(mine, sid, t) {
  if (T !== mine || !mine.D) return;
  if (mine.D.scene.id !== sid) {
    mine.goTo = { sid, t };
    location.hash = hashTo(mine.project, "cut", sid);
    return;
  }
  mine.goTo = null;
  seek(mine, t);
  mine.els.monitor.scrollIntoView({ block: "nearest" });
}

export async function afterWrite(mine, project) {
  if (T !== mine || mine.project !== project) return;
  try {
    await mine.ctx.refreshProject();
  } catch (e) {
    toast(errorText(e), "error");
  }
  if (T !== mine) return;
  try {
    await load(mine, mine.ctx.params[0] || (mine.D ? mine.D.scene.id : undefined)); // the scene they may have gone to meanwhile, not the one of the press
  } catch (e) {
    toast(errorText(e), "error");
  }
}

export function build(mine) {
  const els = mine.els;
  const E = mine.eng;
  const [va, vb] = E.vids;
  for (const v of E.vids) {
    // paused, nothing ticks: when a file's metadata or a seek lands, check the picture is still where the clock is
    const recheck = () => {
      if (T !== mine || mine.dead) return;
      if (!E.playing) {
        sync(mine, false);
        paint(mine);
      }
    };
    v.addEventListener("loadedmetadata", recheck);
    v.addEventListener("seeked", recheck);
    v.addEventListener("error", () => {
      if (T !== mine || mine.dead || !v.getAttribute("src") || !v._url) return;
      v._failed = true;
      if (!v.paused) v.pause();
      if (!E.playing) sync(mine, false);
      paint(mine); // the clock keeps running; the monitor says the file could not be played
    });
  }
  els.img = h("img", { class: "tl-still", alt: "" });
  els.img.addEventListener("error", () => {
    if (T !== mine || !els.img.getAttribute("src")) return;
    E.imgFailed = true;
    if (!E.playing) sync(mine, false);
    paint(mine);
  });
  els.img.addEventListener("load", () => { E.imgFailed = false; });
  els.msg = h("div", { class: "tl-msg", attrs: { "aria-live": "polite" } });
  els.monitor = h("div", { class: "tl-monitor" }, va, vb, els.img, els.msg);
  els.now = h("div", { class: "tl-now" });

  els.playBtn = button(act("play"), { kind: "small tl-playbtn", onClick: () => toggle(mine) });
  els.tc = h("span", { class: "tl-tc mono" });
  els.barBeat = h("span", { class: "tl-barbeat muted small" });
  els.length = h("span", { class: "faint small" });
  els.speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => setRate(mine, r) }));
  els.transport = h("div", { class: "row wrap tl-transport" },
    els.playBtn,
    button(act("to_start", "To Start"), { small: true, onClick: () => seek(mine, 0) }),
    button(act("frame_back"), { small: true, onClick: () => frameStep(mine, -1) }),
    button(act("frame_forward"), { small: true, onClick: () => frameStep(mine, 1) }),
    els.tc, els.length, els.barBeat);

  els.source = h("select", { class: "select", attrs: { "aria-label": "What the picture shows" }, on: { change: () => setSource(mine, els.source.value) } }, SOURCES.map(([id, label]) => h("option", { value: id }, label)));
  els.soundBtn = button(act("mute", "Versions' Own Sound: On"), {
    small: true,
    onClick: () => {
      E.ownSound = !E.ownSound;
      sync(mine, false);
      reflect(mine);
    },
  });
  els.linesBtn = button(act("unmute", "Read the Lines"), {
    small: true,
    onClick: () => {
      E.readLines = !E.readLines;
      if (!E.readLines) stopReading();
      sync(mine, false);
      reflect(mine);
    },
  });
  els.momentBtn = button(act("ask", `Tell ${ai()} About 00:00.00`), { kind: "tl-momentbtn", small: true, onClick: () => tellMoment(mine) });
  const opts = h("div", { class: "row wrap tl-opts" },
    els.source, els.soundBtn, els.linesBtn, h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Speed" } }, els.speedBtns), els.momentBtn);

  els.playhead = h("div", { class: "tl-playhead", attrs: { "aria-hidden": "true" } });
  els.body = h("div", { class: "tl-body" });
  els.rows = h("div", { class: "tl-rows" }, els.body, els.playhead);
  els.lanes = h("div", { class: "tl-lanes" }, els.rows);
  mine.onWheel = (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    zoomBy(mine, e.deltaY < 0 ? 1.25 : 0.8, e.clientX);
  };
  els.lanes.addEventListener("wheel", mine.onWheel, { passive: false });
  const zoom = h("div", { class: "row tl-zoom", title: "Space plays, left and right step a frame, shift steps a bar, Home goes to the start. With a shot chosen, I starts it and O ends it at the frame you see. Ctrl and the wheel zoom." },
    h("span", { class: "faint small" }, "Zoom"),
    h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Zoom" } },
      button(act("zoom_out", "Out"), { small: true, onClick: () => zoomBy(mine, 1 / ZOOM_STEP) }),
      button(act("zoom_in", "In"), { small: true, onClick: () => zoomBy(mine, ZOOM_STEP) }),
      button(act("zoom_fit", "Whole Scene"), { small: true, onClick: () => { fitZoom(mine); renderRows(mine); els.lanes.scrollLeft = 0; paint(mine); } })));
  mine.trim = trimmer({
    show: (at) => {
      const s = chosen(mine);
      const x = s && mine.D.trims.get(s.id);
      pause(mine);
      E.look = at === null || !x ? null : { url: x.url, at, label: `${titleOf(`shot:${s.x.shot}`)}, ${round(at, 2)} s into its version` };
      sync(mine, true);
      paint(mine);
    },
    save: (v, k, shot) => saveTrim(mine, v, k, shot),
    whole: () => arrange(mine, { step: "whole", ...pieceOf(chosen(mine).x) }, "It plays the part that was planned."),
    playIt: () => {
      const s = chosen(mine);
      if (!s) return;
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur(); // space then pauses it
      seek(mine, s.x.start - 1.5);
      play(mine);
    },
    wave: async (x) => {
      const w = Number.isFinite(x.bytes) && x.bytes <= WAVE_MAX_BYTES ? await waveFor(x.url, x.bytes) : null;
      return w && drawWave(w, 0, w.dur, 1200);
    },
  });
  els.cuts = h("div", {});
  els.facts = h("div", { class: "tl-facts" });
  els.sound = h("div", {});
  els.editList = h("div", { class: "fm-out" }, h("p", { class: "muted" }, filmWords()));
  els.side = h("div", { class: "col-p tl-side" }, els.cuts, els.facts);
  mine.watch = cutWatch(mine.ctx, mine.film, (sid, t) => goToMoment(mine, sid, t));

  add(clear(mine.root),
    h("div", { class: "tl-view" },
      h("div", { class: "tl-top" },
        h("div", { class: "col-p tl-watch" }, h("div", { class: "tl-stage" }, els.monitor, els.now), opts),
        els.side),
      h("div", { class: "tl-low" }, h("div", { class: "row wrap tl-run" }, els.transport, zoom), mine.trim.el, els.lanes)));
  mine.built = true;
}

function renderHead(mine) {
  const D = mine.D;
  const els = mine.els;
  els.monitor.style.aspectRatio = String(D.ratio);
  setText(els.length, `of ${fmt.tc(D.length)}`);
}

export async function addNote(mine) {
  if (!mine.D) return;
  const project = mine.project;
  const scene = mine.D.scene.id;
  pause(mine);
  const t = round(Math.min(clockNow(mine.eng), mine.D.length), 2);
  const text = await promptDialog({
    title: `Note at ${fmt.tc(t)}`,
    text: `On ${titleOf(`scene:${scene}`)}.`,
    label: "Note",
    multiline: true,
    required: true,
    confirmLabel: act("note_moment"),
  });
  if (typeof text !== "string") return;
  const ok = await attempt(() => api.note(project, { scope: scene, text, t }), "Note added.");
  if (ok) await afterWrite(mine, project);
}

/** The chat, its box begun with the scene and the playhead's time. */
function tellMoment(mine) {
  if (!mine.D) return;
  pause(mine);
  const t = round(Math.min(clockNow(mine.eng), mine.D.length), 2);
  const scene = mine.D.scene.id;
  mine.ctx.discuss("project", null, { mode: "do", text: `In ${titleOf(`scene:${scene}`)}, at ${fmt.tc(t)}: ` });
}

function onKeyDown(e) {
  const mine = T;
  if (!mine || !mine.built || !mine.D) return;
  if (e.key === "Escape" && mine.drag) {
    e.preventDefault();
    cancelDrag(mine);
    return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (isTyping(e) || overlayOpen()) return;
  switch (e.key) {
    case " ": {
      // a focused control outside the transport keeps its own space key
      const ctl = e.target && e.target.closest ? e.target.closest("button, a, [role=button], summary") : null;
      if (ctl && !mine.els.transport.contains(ctl)) return;
      if (!e.repeat) toggle(mine);
      break;
    }
    case "ArrowLeft":
      if (e.shiftKey) barStep(mine, -1);
      else frameStep(mine, -1);
      break;
    case "ArrowRight":
      if (e.shiftKey) barStep(mine, 1);
      else frameStep(mine, 1);
      break;
    case "Home":
      seek(mine, 0);
      break;
    case "i":
    case "o":
      mine.trim.here(e.key === "i" ? "in" : "out");
      break;
    default:
      return;
  }
  e.preventDefault();
}

/** A focused transport button would click on the space key's release; the key already played or paused. */
function onKeyUp(e) {
  const mine = T;
  if (!mine || !mine.built || e.key !== " " || isTyping(e) || overlayOpen()) return;
  if (e.target instanceof HTMLButtonElement && mine.els.transport.contains(e.target)) e.preventDefault();
}

/** A file dropped beside the drop zone would make the browser open it and leave the desk. */
function dragGuard(e) {
  if (e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault();
}

export default {
  async mount(el, ctx) {
    const mine = newState(el, ctx);
    T = mine;
    mine.unwatch = watchForms(() => formsChanged(mine));
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    document.addEventListener("dragover", dragGuard);
    document.addEventListener("drop", dragGuard);
    el.classList.add("framed");
    add(el, h("div", { class: "muted col-p" }, spinner(), " Loading the cut..."));
    try {
      await load(mine, ctx.params[0]);
    } catch (e) {
      if (T === mine && !mine.built) add(clear(el), h("div", { class: "banner red" }, errorText(e)));
      return;
    }
    if (T === mine) loadInbox(mine);
    if (T === mine && mine.film) findPreview(mine);
  },

  async update(ctx) {
    const mine = T;
    if (!mine) return;
    mine.ctx = ctx;
    if (ctx.project !== mine.project) return; // a project change remounts the view
    const want = ctx.params[0] || (mine.D ? mine.D.scene.id : undefined);
    try {
      await load(mine, want);
    } catch (e) {
      if (T !== mine) return;
      if (!mine.built) add(clear(mine.root), h("div", { class: "banner red" }, errorText(e)));
      else throw e;
      return;
    }
    if (T === mine) loadInbox(mine);
  },

  unmount() {
    const mine = T;
    if (mine && mine.trim) mine.trim.flush(); // key presses not saved yet
    T = null;
    document.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("keyup", onKeyUp);
    document.removeEventListener("dragover", dragGuard);
    document.removeEventListener("drop", dragGuard);
    if (!mine) return;
    mine.unwatch();
    mine.root.classList.remove("framed");
    mine.dead = true;
    if (mine.drag) {
      mine.drag.cleanup();
      mine.drag = null;
    }
    const E = mine.eng;
    E.playing = false;
    if (E.raf) cancelAnimationFrame(E.raf);
    E.raf = 0;
    for (const v of E.vids) unload(v);
    for (const rec of E.audio.values()) destroyRec(rec);
    E.audio.clear();
    for (const own of E.own.values()) destroyRec(own);
    E.own.clear();
    dropLines(E);
    if (E.actx) {
      E.actx.close().catch(() => {});
      E.actx = null;
    }
    if (mine.els.lanes && mine.onWheel) mine.els.lanes.removeEventListener("wheel", mine.onWheel);
  },
};
