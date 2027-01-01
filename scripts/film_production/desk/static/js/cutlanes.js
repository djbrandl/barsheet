// barsheet: the lanes of the Cut step: the ruler, the takes, the lines and the sounds, dragging a sound along them, and adding one
// (views/cut.js).

import { api } from "./api.js";
import { h, add, clear, fmt, button, field, toast, modal, errorText } from "./ui.js";
import { act } from "./icons.js";
import { afterSave } from "./bar.js";
import { mark } from "./kinds.js";
import { titleOf, shortTitle } from "./names.js";
import { sizeWords } from "./words.js";
import { drawWave } from "./wave.js";
import { LABEL_W, ZOOM_MIN, ZOOM_MAX, AT_MIN, AT_MAX, AUDIO_EXT, KIND_ORDER, KINDS, NOT_PLAYED, objs, clamp, round, playable, lensWords, patch, isAudioName } from "./cutdata.js";
import { T, afterWrite } from "./views/cut.js";
import { gapsOf, clockNow, sync, lineHeard, play, halt, seek, paint, reconcileAudio, recSpan, recHeard, hearAt } from "./cutplay.js";
import { volume } from "./volume.js";
import { select, shotName, span, soundUnsaved, pressSound, saveVolume, muteSound } from "./cutfacts.js";

export function fitZoom(mine) {
  const L = Math.max(mine.D ? mine.D.length : 0, 1);
  const w = mine.els.lanes && mine.els.lanes.clientWidth > LABEL_W + 100 ? mine.els.lanes.clientWidth - LABEL_W - 16 : 900;
  mine.zoom = clamp(w / L, ZOOM_MIN, ZOOM_MAX);
}

export function zoomBy(mine, factor, clientX) {
  if (!mine.D || mine.zoom === null) return;
  const lanes = mine.els.lanes;
  const rect = lanes.getBoundingClientRect();
  let mx;
  if (clientX !== undefined) mx = clientX - rect.left;
  else {
    // the buttons zoom around the playhead when it is in view, else around the middle
    const px = LABEL_W + clockNow(mine.eng) * mine.zoom - lanes.scrollLeft;
    mx = px >= LABEL_W && px <= lanes.clientWidth ? px : (LABEL_W + lanes.clientWidth) / 2;
  }
  mx = Math.max(LABEL_W, mx);
  const at = (lanes.scrollLeft + mx - LABEL_W) / mine.zoom;
  const z = clamp(mine.zoom * factor, ZOOM_MIN, ZOOM_MAX);
  if (z === mine.zoom) return;
  mine.zoom = z;
  renderRows(mine);
  lanes.scrollLeft = Math.max(0, at * z - (mx - LABEL_W));
  paint(mine);
}

function rowsSig(mine) {
  const D = mine.D;
  const E = mine.eng;
  const recs = [...E.audio.values()].map((r) => [r.id, round(r.at, 3), r.in, r.gainDb, r.mute, r.trimEnd, r.fadeIn, r.fadeOut, r.run, r.dur > 0 ? round(r.dur, 2) : 0, r.wave ? 1 : r.wave === null ? 0 : -1, r.failed, !!r.url]);
  return JSON.stringify([
    mine.zoom, D.length, D.barS, D.structure, mine.selected, recs,
    D.shots.map((s) => [s.id, s.shot, s.start, s.end, s.size, s.lens, s.move, s.thumb && s.thumb.url, s.thumb && s.thumb.rough, s.sound.mute]),
    D.jobs.map((j) => [j.id, j.start, j.end, j.take && [j.take.n, j.take.verdict], j.newest && [j.newest.n, j.newest.verdict], j.counts]),
    D.audio.map((a) => [a.id, a.kind, a.label, a.file && a.file.name, soundUnsaved(mine, a)]),
    D.notes, gapsOf(D, mine.source, mine.lens),
    D.lines.map((x) => [x, lineHeard(mine, x), lineSpan(mine, x)]),
  ]);
}

/** Redraw the lanes when what they show changed. Never while a block is held: that would drop the drag. */
export function renderRows(mine) {
  if (!mine.built || !mine.D) return;
  if (mine.drag) {
    mine.rowsPending = true;
    return;
  }
  mine.rowsPending = false;
  const sig = rowsSig(mine);
  if (mine.els.body.dataset.sig === sig) return;
  const active = document.activeElement;
  const key = active && mine.els.body.contains(active) ? active.dataset.key : null;
  mine.els.body.style.width = `${LABEL_W + Math.max(mine.D.length, 1) * mine.zoom}px`;
  patch(mine.els.body, sig, () => rowsView(mine));
  if (key) {
    const again = [...mine.els.body.querySelectorAll("[data-key]")].find((n) => n.dataset.key === key);
    if (again) again.focus({ preventScroll: true });
  }
  paint(mine);
}

function laneRow(label, track, cls) {
  return h("div", { class: `tl-row ${cls}` }, h("div", { class: "tl-label" }, label), track);
}

function rowsView(mine) {
  const D = mine.D;
  const z = mine.zoom;
  const width = Math.max(D.length, 1) * z;
  const track = (...kids) => h("div", { class: "tl-track", style: { width: `${width}px` } }, kids);
  const place = (start, end) => ({ left: `${start * z}px`, width: `${Math.max(2, (end - start) * z)}px` });
  const rows = [];

  // ruler
  const ruler = track(rulerMarks(D, z, width));
  ruler.classList.add("tl-ruler-track");
  ruler.addEventListener("pointerdown", (e) => rulerDown(mine, e, ruler));
  rows.push(laneRow(h("span", { class: "faint small" }, D.barS ? "Seconds, bars" : "Seconds"), ruler, "tl-ruler"));

  // notes
  if (D.notes.length) {
    rows.push(laneRow(h("span", {}, "Notes"), track(D.notes.map((n, i) =>
      h("button", {
        class: "tl-note", type: "button", style: { left: `${n.t * z}px` }, dataset: { key: `note:${i}` },
        attrs: { "aria-label": `Note at ${fmt.tc(n.t)}: ${n.text}` },
        on: { click: () => seek(mine, n.t) },
      }, h("span", { class: "tl-tip" },
        h("span", { class: "mono faint" }, fmt.tc(n.t)),
        n.by ? h("span", { class: "faint" }, ` · ${n.by}`) : null,
        n.date ? h("span", { class: "faint" }, ` · ${fmt.date(n.date)}`) : null,
        h("span", { class: "tl-tip-text" }, n.text))))), "tl-notes"));
  }

  // structure
  if (D.structure.length) {
    rows.push(laneRow(h("span", {}, "Structure"), track(D.structure.map((s) => {
      const text = [s.title || s.id, s.part].filter(Boolean).join(", ");
      return h("div", { class: "tl-block tl-struct", style: place(s.start, s.end), title: `${text}, ${fmt.tc(s.start)} to ${fmt.tc(s.end)}` },
        h("span", { class: "truncate" }, text));
    })), "tl-structure"));
  }

  // shots
  rows.push(laneRow(h("span", {}, "Shots"), D.shots.length
    ? track(D.shots.map((s) => {
        const w = (s.end - s.start) * z;
        const facts = [s.sound.mute ? "sound muted" : "", sizeWords(s.size), lensWords(s.lens)].filter(Boolean).join(", ");
        const key = `shot:${s.id}`;
        return h("button", {
          class: `tl-block tl-shot${mine.selected === key ? " selected" : ""}`, type: "button", style: place(s.start, s.end), dataset: { key: `shot:${s.id}` },
          title: `${shotName(D, s)}, ${span(s)}${s.thumb && s.thumb.rough ? ", its picture is a rough still" : ""}`,
          on: { click: () => select(mine, key) },
        },
          w >= 110 && playable(s.thumb, "image") ? h("img", { class: "tl-shot-thumb", src: s.thumb.url, alt: "", loading: "lazy", on: { error: (e) => e.currentTarget.remove() } }) : null,
          w >= 110 && playable(s.thumb, "image") && s.thumb.rough ? h("span", { class: "bs-rough" }, "rough") : null,
          h("span", { class: "tl-shot-text" },
            h("span", { class: "truncate" }, shortTitle(`shot:${s.shot}`)),
            facts ? h("span", { class: "faint truncate" }, facts) : null));
      }))
    : track(h("span", { class: "tl-lane-empty" }, "No shots yet")), "tl-shots"));

  // takes
  rows.push(laneRow(h("span", {}, "Takes"), D.jobs.length
    ? track(D.jobs.map((j) => {
        const shown = j.take || j.newest;
        const counts = [`${j.counts.total} ${j.counts.total === 1 ? "version" : "versions"}`, j.counts.waits ? `${j.counts.waits} ${j.counts.waits === 1 ? "waits" : "wait"}` : null].filter(Boolean).join(", ");
        const key = `job:${j.key}`;
        const at = shown ? `take:${j.id}/${shown.n}` : `job:${j.id}`;
        const name = shown ? titleOf(at) : "No version yet";
        return h("button", {
          class: `tl-block tl-take ${j.take ? "picked" : "none"}${mine.selected === key ? " selected" : ""}`, type: "button", style: place(j.start, j.end), dataset: { key },
          title: name,
          on: { click: () => select(mine, key) },
        },
          h("span", { class: "truncate" }, mark(at), " ", name),
          h("span", { class: "faint truncate" }, shown ? counts : titleOf(at)));
      }), gapsOf(D, mine.source, mine.lens).map((g) => h("div", { class: "tl-block tl-gap", style: place(g.start, g.end), title: `${titleOf(`take:${g.job}/${g.n}`)} ends here, ${round(g.end - g.start, 1)} s before its shots do` }, h("span", { class: "truncate" }, `${round(g.end - g.start, 1)} s short`))))
    : track(h("span", { class: "tl-lane-empty" }, "No takes yet")), "tl-takes"));

  // what is said: read only here
  rows.push(laneRow(h("span", { title: "A line is moved on the film's Bar Sheet page" }, "Lines"), D.lines.length
    ? track(D.lines.map((x) => lineChip(mine, x, place)))
    : track(h("span", { class: "tl-lane-empty" }, "Nobody speaks in what plays here")), "tl-lines"));

  // sound, song first, then voice, then sfx
  const entries = [...D.audio]
    .filter((a, i, all) => all.findIndex((b) => b.id === a.id) === i)
    .sort((a, b) => (KIND_ORDER[a.kind] ?? 3) - (KIND_ORDER[b.kind] ?? 3) || a.at - b.at || a.id.localeCompare(b.id));
  if (!entries.length) {
    rows.push(laneRow(h("span", {}, "Sound"), track(h("span", { class: "tl-lane-empty" }, "No sound on this scene yet.")), "tl-audio-row"));
  }
  for (const a of entries) {
    const rec = mine.eng.audio.get(a.id);
    if (rec) rows.push(audioRow(mine, a, rec, track, z));
  }
  return rows;
}

function rulerMarks(D, z, width) {
  const L = Math.max(D.length, 1);
  const marks = [];
  const step = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find((s) => s * z >= 64) || 600;
  const label = (s) => (step < 1 ? fmt.tc(s) : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);
  for (let i = 0; i * step <= L + 1e-9; i++) {
    const s = i * step;
    marks.push(h("span", { class: "tl-tick", style: { left: `${s * z}px` } }, h("span", { class: "tl-tick-label" }, label(s))));
  }
  if (D.barS) {
    const every = [1, 2, 4, 8, 16, 32, 64, 128].find((k) => k * D.barS * z >= 30) || 128;
    for (let b = 0; b * D.barS <= L + 1e-9; b += every) {
      marks.push(h("span", { class: "tl-tick bar", style: { left: `${b * D.barS * z}px` } }, h("span", { class: "tl-tick-label" }, String(b + 1))));
    }
  }
  return h("div", { class: "tl-ruler-marks", style: { width: `${width}px` } }, marks);
}

function rulerDown(mine, e, ruler) {
  if (e.button !== 0) return;
  e.preventDefault();
  const at = (ev) => (ev.clientX - ruler.getBoundingClientRect().left) / mine.zoom;
  try {
    ruler.setPointerCapture(e.pointerId);
  } catch {
    // capture is a nicety: without it the drag ends when the pointer leaves the ruler
  }
  // While the button is down the clock is held and every element parked with it (a scrub); on release playback
  // resumes from where the pointer left the playhead, the clock re-anchored at that instant.
  const resume = mine.eng.playing;
  if (resume) halt(mine, at(e));
  else seek(mine, at(e));
  let ended = false;
  const move = (ev) => { if (ev.pointerId === e.pointerId && T === mine && !ended) seek(mine, at(ev)); };
  const up = (ev) => {
    if (ev.pointerId !== e.pointerId || ended) return;
    ended = true;
    if (resume && T === mine && !mine.eng.playing && mine.D && mine.eng.t < mine.D.length - 1e-3) play(mine);
    ruler.removeEventListener("pointermove", move);
    ruler.removeEventListener("pointerup", up);
    ruler.removeEventListener("pointercancel", up);
    ruler.removeEventListener("lostpointercapture", up);
  };
  ruler.addEventListener("pointermove", move);
  ruler.addEventListener("pointerup", up);
  ruler.addEventListener("pointercancel", up);
  ruler.addEventListener("lostpointercapture", up);
}

/** How long a line lasts: its recording, once it is read, else about as long as its words take. */
function lineSpan(mine, x) {
  const at = mine.eng.lines.get(x.id);
  return x.file && at && at.rec.dur > x.in ? at.rec.dur - x.in : x.len;
}

function lineChip(mine, x, place) {
  const heard = lineHeard(mine, x);
  const why = heard === "take" ? "Said in the take" : heard === "muted" ? "Said in the take, whose own sound is muted here" : heard === "sound" ? `Laid as a sound below${x.laid === "muted" ? ", muted" : ""}`
    : !x.file ? "Not recorded yet: a voice of this PC reads it" : mine.eng.lines.get(x.id)?.rec.failed ? "Its recording could not be played" : "Its recording plays here";
  const who = x.who || "Somebody";
  return h("button", { type: "button", class: `tl-block tl-line${x.file ? "" : " bare"}${heard ? " heard" : ""}`, style: place(x.at, x.at + lineSpan(mine, x)), dataset: { key: `line:${x.id}` },
    title: `${who}: ${x.text}\n${why}. ${x.placed ? `At ${fmt.tc(x.at)}` : "Its time is not set: this is a guess"}. A line is moved on the film's Bar Sheet page.`,
    on: { click: () => seek(mine, x.at) } }, h("span", { class: "truncate" }, h("b", {}, who), ` ${x.text}`));
}

function audioRow(mine, a, rec, track, z) {
  const state = !rec.url ? "file missing" : rec.failed ? NOT_PLAYED : "";
  const block = h("div", {
    class: `tl-block tl-audio${mine.selected === `audio:${a.id}` ? " selected" : ""}${a.mute ? " muted" : ""}${rec.dur > 0 ? "" : " unknown"}`,
    dataset: { key: `audio:${a.id}` },
    attrs: { tabindex: "0", role: "button", "aria-label": `${a.label || a.id}, ${a.kind}, starts at ${fmt.tc(Math.max(0, rec.at))}${rec.at < 0 ? " before the scene" : ""}. ${a.ofFilm ? "The film's song." : "Drag sideways to move it, its ends to trim it."}` },
  });
  fillBlock(mine, a, rec, block, z, state ? h("span", { class: "tl-audio-state red" }, state) : a.mute ? h("span", { class: "tl-audio-state" }, "muted in the cut") : null);
  if (a.ofFilm) block.addEventListener("click", () => select(mine, `audio:${a.id}`)); // it keeps step with the film: not dragged
  else block.addEventListener("pointerdown", (e) => dragDown(mine, e, a.id, block));
  block.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      e.stopPropagation();
      select(mine, `audio:${a.id}`);
    }
  });
  const muteBtn = button(act(a.mute ? "unmute" : "mute"), { small: true, kind: "ghost", title: `${a.mute ? "It is heard in the cut again" : "It is silent in the cut"}${a.ofFilm ? ", in every scene" : ""}`,
    onClick: () => muteSound(mine, a) });
  muteBtn.dataset.key = `mute:${a.id}`;
  const sid = mine.D.scene.id;
  const vol = volume({ key: `audio:${a.id}`, of: a.label || "the sound", value: a.gainDb, mute: a.mute, off: a.mute ? "It is muted. Unmute it first." : "",
    hear: (db) => hearAt(mine, { audio: a.id }, db), save: (db) => saveVolume(mine, sid, { audio: a }, db) });
  const label = h("div", { class: "tl-audio-label" },
    h("span", { class: "truncate", title: a.label }, a.label || a.id),
    h("span", { class: "row tl-audio-sub" }, h("span", { class: "faint small" }, a.ofFilm ? "the film's song" : { song: "song", voice: "voice", sfx: "sound" }[a.kind] || "sound"), muteBtn),
    vol,
    mine.selected !== `audio:${a.id}` && soundUnsaved(mine, a) ? h("span", { class: "small muted" }, "Changed, not saved") : null);
  return laneRow(label, track(block), "tl-audio-row");
}

const PARTS = { from: "Where it starts: drag to trim it", to: "Where it ends: drag to trim it", in: "Fade in: drag it to the right", out: "Fade out: drag it to the left" };
const GRIPS_PX = 48; // a narrower block has no room for its handles: its form has the same values

/** What a sound's block shows: its wave, what it comes in and goes out over, and the handles its ends and its fades are dragged by. */
function fillBlock(mine, a, rec, block, z, state) {
  const long = recSpan(mine, rec);
  const px = Math.max(4, long * z);
  const [from, to] = recHeard(mine, rec);
  const at = (t) => (t - rec.at) * z;
  const fade = (s) => Math.min(s, Math.max(0, to - from)) * z;
  const grip = (part, x) => h("span", { class: `tl-cutgrip ${part}`, dataset: { part }, title: PARTS[part], style: { left: `${x}px` } });
  Object.assign(block.style, { left: `${rec.at * z}px`, width: `${px}px` });
  block.title = `${a.label || a.id}: starts at ${rec.at < 0 ? "-" : ""}${fmt.tc(Math.abs(rec.at))}${rec.fadeIn ? `, fades in over ${round(rec.fadeIn, 2)} s` : ""}${rec.fadeOut ? `, fades out over ${round(rec.fadeOut, 2)} s` : ""}`;
  add(clear(block),
    rec.wave && long > 0 ? drawWave(rec.wave, rec.in, (rec.dur > 0 ? rec.dur : rec.wave.dur) - rec.trimEnd, px) : null,
    rec.fadeIn > 0 ? h("span", { class: "tl-fade in", style: { left: `${at(from)}px`, width: `${fade(rec.fadeIn)}px` } }) : null,
    rec.fadeOut > 0 ? h("span", { class: "tl-fade out", style: { left: `${at(to) - fade(rec.fadeOut)}px`, width: `${fade(rec.fadeOut)}px` } }) : null,
    a.ofFilm || !(rec.dur > 0) || px < GRIPS_PX ? null : [grip("from", 0), grip("to", px), grip("in", at(from) + fade(rec.fadeIn)), grip("out", at(to) - fade(rec.fadeOut))],
    state);
}

/** What a handle dragged by so many seconds makes of a sound. Its ends catch on a bar and on a cut of the picture that are near; Alt lets them free. */
function pulled(mine, rec, was, part, by, free) {
  const near = (t) => {
    if (free) return t;
    const b = mine.D.barS;
    const all = [0, mine.D.length, ...mine.D.shots.flatMap((s) => [s.start, s.end]), ...(b ? [Math.round(t / b) * b] : [])];
    const best = all.reduce((x, y) => (Math.abs(y - t) < Math.abs(x - t) ? y : x));
    return Math.abs(best - t) * mine.zoom <= 6 ? best : t;
  };
  const LEAST = 0.05;
  const end = was.at + rec.dur - was.in - was.trimEnd;
  if (part === "from") {
    const skip = clamp(was.in + near(was.at + by) - was.at, 0, rec.dur - was.trimEnd - LEAST);
    return { at: round(was.at + skip - was.in, 3), in: round(skip, 3) };
  }
  if (part === "to") return { trimEnd: round(clamp(was.trimEnd + end - near(end + by), 0, rec.dur - was.in - LEAST), 3) };
  const [a, b] = recHeard(mine, rec);
  return part === "in" ? { fadeIn: round(clamp(was.fadeIn + by, 0, b - a), 2) } : { fadeOut: round(clamp(was.fadeOut - by, 0, b - a), 2) };
}

function snapAt(mine, at, free) {
  const b = mine.D.barS;
  const v = b && !free ? Math.round(at / b) * b : at;
  return clamp(v, AT_MIN, AT_MAX);
}

function dragDown(mine, e, id, block) {
  if (e.button !== 0 || mine.drag) return;
  const rec = mine.eng.audio.get(id);
  if (!rec) return;
  e.preventDefault();
  block.focus({ preventScroll: true });
  try {
    block.setPointerCapture(e.pointerId);
  } catch {
    // without capture a release outside the block still arrives through lostpointercapture or the document
  }
  const part = (e.target.closest("[data-part]") || { dataset: {} }).dataset.part || "";
  const was = { at: rec.at, in: rec.in, trimEnd: rec.trimEnd, fadeIn: rec.fadeIn, fadeOut: rec.fadeOut };
  if (part) for (const k of ["fadeIn", "fadeOut"]) was[k] = Math.min(was[k], Math.max(0, recHeard(mine, rec)[1] - recHeard(mine, rec)[0]));
  const d = { id, pointerId: e.pointerId, x0: e.clientX, at0: rec.at, at: rec.at, moved: false, block, rec, part, was, now: null };
  mine.drag = d;
  const move = (ev) => {
    if (ev.pointerId !== d.pointerId || mine.drag !== d) return;
    const dx = ev.clientX - d.x0;
    if (!d.moved && Math.abs(dx) < 4) return;
    d.moved = true;
    if (d.part) {
      d.now = pulled(mine, rec, d.was, d.part, dx / mine.zoom, ev.altKey);
      Object.assign(rec, d.now); // heard at once, as it is seen
      fillBlock(mine, mine.D.audio.find((x) => x.id === id) || { id }, rec, block, mine.zoom, null);
      return;
    }
    d.at = snapAt(mine, d.at0 + dx / mine.zoom, ev.altKey);
    rec.at = d.at; // the sound follows the block at once
    block.style.left = `${d.at * mine.zoom}px`;
    block.title = `starts at ${d.at < 0 ? "-" : ""}${fmt.tc(Math.abs(d.at))}`;
  };
  const done = (commit) => (ev) => {
    if (ev && ev.pointerId !== undefined && ev.pointerId !== d.pointerId) return;
    endDrag(mine, d, commit);
  };
  d.cleanup = () => {
    block.removeEventListener("pointermove", move);
    block.removeEventListener("pointerup", d.onUp);
    block.removeEventListener("pointercancel", d.onCancel);
    block.removeEventListener("lostpointercapture", d.onUp);
  };
  d.onUp = done(true);
  d.onCancel = done(false);
  block.addEventListener("pointermove", move);
  block.addEventListener("pointerup", d.onUp); // with capture this arrives wherever the button is released
  block.addEventListener("pointercancel", d.onCancel);
  block.addEventListener("lostpointercapture", d.onUp);
}

async function endDrag(mine, d, commit) {
  if (mine.drag !== d) return;
  mine.drag = null;
  d.cleanup();
  try {
    if (d.block.hasPointerCapture && d.block.hasPointerCapture(d.pointerId)) d.block.releasePointerCapture(d.pointerId);
  } catch {
    // already released
  }
  const server = () => {
    const a = mine.D && mine.D.audio.find((x) => x.id === d.id);
    return a ? a.at : d.at0;
  };
  if (d.part && d.moved) return void endPull(mine, d, commit);
  if (!d.moved) {
    select(mine, `audio:${d.id}`);
    if (mine.rowsPending) renderRows(mine);
    return;
  }
  if (!commit || Math.abs(d.at - d.at0) < 1e-6) {
    d.rec.at = mine.holds.has(d.id) ? mine.holds.get(d.id) : server();
    renderRows(mine);
    if (!mine.eng.playing) sync(mine, true);
    return;
  }
  const project = mine.project;
  const scene = mine.D.scene.id;
  const at = round(d.at, 3);
  mine.holds.set(d.id, at);
  d.rec.at = at;
  renderRows(mine);
  if (!mine.eng.playing) sync(mine, true);
  let res;
  try {
    res = await api.audioSet(project, { scene, id: d.id, at });
  } catch (e) {
    toast(errorText(e), "error");
    if (T !== mine) return;
    if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
    if (!mine.holds.has(d.id) && !(mine.drag && mine.drag.id === d.id)) d.rec.at = server(); // a failed save puts it back
    renderRows(mine);
    if (!mine.eng.playing) sync(mine, true);
    return;
  }
  afterSave(mine.ctx, { change: { n: res.n } }, `It starts at ${fmt.tc(Math.max(0, at))} now.`, { after: () => afterWrite(mine, project) });
  await afterWrite(mine, project);
  if (T !== mine) return;
  if (mine.holds.get(d.id) === at) mine.holds.delete(d.id);
  if (mine.D && !(mine.drag && mine.drag.id === d.id)) reconcileAudio(mine);
  renderRows(mine);
}

/** An end or a fade of a sound was dragged: one save with its Undo, or as it was. */
async function endPull(mine, d, commit) {
  const { rec, was, now } = d;
  const names = { at: "at", in: "in", trimEnd: "end", fadeIn: "fade_in", fadeOut: "fade_out" };
  const values = Object.fromEntries(Object.entries(now || {}).filter(([k, v]) => Math.abs(v - was[k]) > 1e-6).map(([k, v]) => [names[k], v]));
  if (!commit) Object.assign(rec, was);
  const save = commit && Object.keys(values).length;
  const said = { from: `It starts at ${fmt.tc(Math.max(0, rec.at))} now.`, to: `It ends at ${fmt.tc(Math.max(0, rec.at + recSpan(mine, rec)))} now.`, in: rec.fadeIn ? `It fades in over ${rec.fadeIn} s.` : "It does not fade in.", out: rec.fadeOut ? `It fades out over ${rec.fadeOut} s.` : "It does not fade out." }[d.part];
  renderRows(mine);
  if (!mine.eng.playing) sync(mine, true);
  if (!save || await pressSound(mine, d.id, values, said) || T !== mine || !mine.D) return;
  reconcileAudio(mine); // it was not saved: as it is in the cut
  renderRows(mine);
}

export function cancelDrag(mine) {
  if (mine.drag) endDrag(mine, mine.drag, false);
}

export async function loadInbox(mine) {
  const seq = ++mine.inboxSeq;
  let d;
  try {
    d = await api.refs(mine.project);
  } catch {
    return; // the inbox list is a convenience; the drop zone still works
  }
  if (T !== mine || seq !== mine.inboxSeq || !mine.built) return;
  mine.inbox = objs(d && d.inbox).filter((f) => f.kind === "audio" && f.exists && f.path);
  renderSound(mine);
}

export function renderSound(mine) {
  const box = mine.els.sound;
  if (!box.firstChild) {
    const input = h("input", {
      type: "file", multiple: true, accept: AUDIO_EXT.join(","), class: "tl-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
      on: { change: () => { const picked = [...input.files]; input.value = ""; uploadAudio(mine, picked); } },
    });
    const drop = h("div", {
      class: "tl-drop",
      on: {
        dragenter: (e) => { e.preventDefault(); drop.classList.add("over"); },
        dragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
        dragleave: () => drop.classList.remove("over"),
        drop: (e) => { e.preventDefault(); drop.classList.remove("over"); uploadAudio(mine, [...e.dataTransfer.files]); },
      },
    },
      h("span", { class: "muted" }, "Drop a song, a voice line or a sound here"),
      button(act("upload", "Choose a File"), { small: true, onClick: () => input.click() }),
      input);
    mine.els.pickSound = input;
    mine.els.report = h("div", { class: "tl-report" });
    mine.els.inboxList = h("div", {});
    add(box, drop, mine.els.report, mine.els.inboxList);
  }
  const files = mine.inbox;
  patch(mine.els.inboxList, JSON.stringify(files === null ? null : files.map((f) => [f.path, f.bytes])), () => {
    if (!files || !files.length) return null;
    return h("div", { class: "col tl-inbox" },
      h("div", { class: "faint small" }, "Already dropped in, on no scene yet"),
      files.map((f) => h("div", { class: "tl-inbox-item" },
        h("span", { class: "truncate", title: f.path }, f.name),
        f.url ? h("audio", { src: f.url, controls: true, preload: "none" }) : h("span", {}),
        button(act("add_sound"), { small: true, onClick: () => addForm(mine, f) }))));
  });
}

async function uploadAudio(mine, files) {
  if (T !== mine || !files.length) return;
  const sound = files.filter((f) => isAudioName(f.name));
  if (sound.length < files.length) toast("Only sound files (wav, mp3, flac, ogg, m4a) can be added here.", "error");
  if (!sound.length) return;
  if (mine.uploading) return toast("An upload is still running.", "info");
  const project = mine.project;
  mine.uploading = true;
  const report = mine.els.report;
  clear(report);
  const uploaded = [];
  for (const f of sound) {
    const state = h("span", { class: "small muted" }, "sending 0%");
    add(report, h("div", { class: "tl-upline" }, h("span", { class: "mono small truncate", title: f.name }, f.name), state));
    try {
      const r = await api.upload(project, f, (fraction) => { state.textContent = `sending ${Math.round(fraction * 100)}%`; });
      state.textContent = "here";
      state.className = "small green";
      if (r && r.file && r.file.path) uploaded.push(r.file);
    } catch (e) {
      state.textContent = errorText(e);
      state.className = "small red";
    }
  }
  mine.uploading = false;
  if (T !== mine) return;
  await loadInbox(mine);
  if (T !== mine) return;
  if (uploaded.length === 1) addForm(mine, uploaded[0]);
}

function addForm(mine, file) {
  if (T !== mine || !mine.D) return;
  const project = mine.project;
  const scene = mine.D.scene.id;
  const group = `tl-kind-${++mine.kindSeq}`;
  const radios = KINDS.map(([id, label]) => {
    const r = h("input", { type: "radio", name: group, value: id });
    return { id, r, node: h("label", { class: "row tl-check" }, r, h("span", {}, label)) };
  });
  const label = h("input", { class: "input", type: "text", maxLength: 120 });
  const at = h("input", { class: "input narrow", type: "number", step: "0.01", min: String(AT_MIN) });
  at.value = String(round(Math.min(clockNow(mine.eng), mine.D.length), 2));
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  const kind = () => (radios.find((x) => x.r.checked) || {}).id || null;
  let m = null;
  let busy = false;
  const ready = () => { if (m) m.buttons[1].disabled = !kind() || busy; };
  for (const x of radios) x.r.addEventListener("change", ready);
  const confirm = async () => {
    if (busy) return;
    problem.textContent = "";
    const k = kind();
    if (!k) return void (problem.textContent = "Choose what this sound is.");
    const rawAt = at.value.trim();
    const sec = rawAt === "" ? 0 : Number(rawAt);
    if (!Number.isFinite(sec) || sec < AT_MIN || sec > AT_MAX) return void (problem.textContent = `Starts at must be a number of seconds from ${AT_MIN}.`);
    const lab = label.value.trim();
    if (lab.length > 120) return void (problem.textContent = "The label is over 120 characters.");
    const body = { scene, file: file.path, kind: k, at: round(sec, 3) };
    if (lab) body.label = lab;
    busy = true;
    ready();
    let res;
    try {
      res = await api.audioAdd(project, body);
    } catch (e) {
      problem.textContent = errorText(e);
      busy = false;
      ready();
      return;
    }
    m.close();
    afterSave(mine.ctx, { change: { n: res.n } }, "The sound is on the cut.", { after: () => afterWrite(mine, project) });
    if (T !== mine) return;
    clear(mine.els.report); // the upload's "in the inbox" line is no longer true: the file moved to the scene's sound
    await afterWrite(mine, project);
    if (T === mine) loadInbox(mine);
  };
  m = modal({
    title: `Add ${file.name}`,
    body: [
            h("div", { class: "field" }, h("span", { class: "label" }, "What is it?"), h("div", { class: "row wrap", attrs: { role: "radiogroup", "aria-label": "Kind" } }, radios.map((x) => x.node))),
      field("Name", label, "Empty: the file's name."),
      field("Starts at (seconds into the scene)", at, "Set to where you stopped."),
      problem,
    ],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("add_sound"), kind: "primary", onClick: () => confirm() }],
  });
  ready();
}
