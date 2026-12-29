// barsheet: Recordings, on Assets: a sound file of somebody speaking, and the lines cut from it. A stretch is chosen on the wave (a
// press takes what is said between two pauses, a drag takes any stretch, the two ends move), then it is said whose line it
// is. The line keeps the piece as its own recording, which the runs that film it send. Nothing here is on the cut, and
// the recording itself never changes.

import { h, add, clear, button, field, attempt } from "../ui.js";
import { act, relabel } from "../icons.js";
import { api } from "../api.js";
import { afterSave } from "../bar.js";
import { plainHead, links, props } from "../thing.js";
import { recordOf, recordRows, nameRow } from "../things.js";
import { vocab, routeWords } from "../forms.js";
import { fieldOf, ref, isIn, markOf, stateOf, meter } from "../kinds.js";
import { LINKS, STATES } from "../schema.js";
import { listPick } from "../picker.js";
import { titleOf, inWords, nameOf } from "../names.js";
import { waveFor, drawWave, stretches } from "../wave.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LEAST_S = 0.2; // recordings.py
const MOST_S = 30;
const FILE_S = 2; // a shorter one gets silence behind it
const RATE = 8000; // enough to see speech, and an hour of it stays small
const HIGH = 120;
const KEEP = new Map(); // recording id -> what is chosen on it, kept across redraws and visits
const NEW = "new";
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const tidy = (x) => Math.round(x * 1000) / 1000;
const round = (x) => Math.round(x * 100) / 100;
const clock = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

let asked = null; // the line somebody came here to cut: "<scene>/<line>"
export const cutFor = (line) => { asked = line; };

/** The recordings of a world: every sound of the library that lines are cut from, or could be. */
export function recordingsOf(library) {
  const from = new Set(arr(library).map((e) => e.cut_from && e.cut_from.ref).filter(Boolean));
  return arr(library).filter((e) => e.kind === "audio" && !e.to_make && !e.cut_from && (from.has(e.id) || !arr(e.tags).includes("line")));
}

const chosenOf = (id) => {
  if (!KEEP.has(id)) KEEP.set(id, { ...NOTHING, zoom: 1, left: 0 });
  return KEEP.get(id);
};
const NOTHING = { in: null, out: null, line: null, who: "", text: null, scene: "", picked: false }; // picked: its line, speaker or scene was chosen by hand

/** Open the piece a line was cut from, ready to be cut again. */
export function choosePiece(e) {
  Object.assign(chosenOf(e.cut_from.ref), { in: e.cut_from.in_s, out: e.cut_from.out_s, line: null, text: null, piece: e.id });
}

// ----------------------------------------------------------------------------- whose line it is
/** Every line of the film, those the script holds and nobody added yet too: [{key, scene, id, who, text, recording}]. */
function linesOf(o) {
  return arr(o.model && o.model.scenes).filter((sc) => !o.film || !sc.film || sc.film === o.film).flatMap((sc) => [
    ...arr(sc.lines).map((ln) => ({ key: `${sc.sid}/${ln.id}`, scene: sc.sid, id: ln.id, who: ln.who, text: ln.text, recording: ln.recording })),
    ...arr(sc.script_lines).map((ln, i) => ({ key: `${sc.sid}|${i}`, scene: sc.sid, id: null, who: ln.who, text: ln.text, recording: null }))]);
}

function lineChosen(R, o) {
  const all = linesOf(o);
  if (R.piece) {
    const its = all.find((x) => x.recording && x.recording.id === R.piece);
    R.piece = null;
    if (its) R.line = its.key;
  }
  if (asked && all.some((x) => x.key === asked)) { R.line = asked; R.text = null; }
  asked = null;
  if (R.line === NEW) return null;
  const x = all.find((y) => y.key === R.line) || all.find((y) => !y.recording) || null;
  R.line = x ? x.key : NEW;
  return x;
}

/** Which runs send a line's recording, and which do not yet, out of what the save said. */
export function sentWith(res) {
  const runs = (word) => arr(res.lines).flatMap((l) => { const m = new RegExp(`; ${word} by (?:take|job)s? ([^;]+)`).exec(l); return m ? m[1].split(", ").map((id) => inWords(`job:${id.trim()}`)) : []; });
  const [goes, not] = [runs("sent"), runs("not sent")];
  return [goes.length ? `${goes.join(", ")} ${goes.length === 1 ? "sends" : "send"} it.` : not.length ? "" : "The takes you make for this line will send it.",
    not.length ? `${not.join(", ")} ${not.length === 1 ? "has a version" : "have versions"} in the cut and ${not.length === 1 ? "does" : "do"} not send it yet: press Attach What Is Missing there.` : ""].filter(Boolean).join(" ");
}

// ----------------------------------------------------------------------------- its form
/** What is said of the recording itself, saved by Update Recording. The cut below is no part of it: only Cut Line makes one. */
function detailsOf(e, o, record) {
  const row = (key, kind, more = {}) => ({ key, kind, value: e[key], off: e.state === "locked" && arr(o.held).includes(key) ? "It is locked. Unlock it first, under More." : "", body: (v) => ({ op: "ref.set", id: e.id, [key]: v }), ...more });
  const m = o.model || {};
  const names = (list) => arr(list).map((x) => x.name);
  const all = recordRows(o.ctx, record, `library:${e.id}`, "library", [
    nameRow(e.name, (name) => ({ op: "ref.set", id: e.id, name }), nameOf(`library:${e.id}`)), row("about", "area", { placeholder: "What is said in it" }),
    row("tags", "text", { value: arr(e.tags).join(", "), parse: (v) => v.split(",").map((x) => x.trim()).filter(Boolean) }),
    row("cast", "checks", { options: names(o.cast), empty: "No cast yet." }), row("locations", "checks", { options: names(m.locations), empty: "No places yet." }),
    row("props", "checks", { options: names(m.props), empty: "No props yet." }), row("scenes", "checks", { options: arr(m.scenes).map((s) => [s.sid, titleOf(`scene:${s.sid}`)]), empty: "No scenes yet." }),
    row("route", "select", { options: [["", "Not set"], ...vocab({ model: m }, "lib_routes").map((r) => [r, routeWords(m, r)])] }),
    row("prompt", "area"), row("surface", "text"),
    row("uses", "num", { parse: (v) => { if (v !== "" && !/^\d+$/.test(v)) throw new Error("Enter a whole number."); return v === "" ? "" : Number(v); } }), row("real", "text")]);
  const item = `library:${e.id}`;
  return h("div", {}, props(o.ctx, item, all.slice(0, 2)), h("details", { class: "fold-p" }, h("summary", {}, "More about this recording"), props(o.ctx, item, all.slice(2))));
}

// ----------------------------------------------------------------------------- the page
/** opts: {ctx, project, film, model, library, cast, held (what its lock guards), out, bar(spec), refresh()}. */
export function recordingView(e, o) {
  if (!e) return h("div", {}, plainHead("Recordings", "recording:"),
    h("div", { class: "tl-drop" }, h("span", { class: "muted" }, "Drop a recording here: yourself, or somebody else, saying one line or many.")), o.out);
  const R = chosenOf(e.id);
  const f = e.file;
  const pieces = arr(o.library).filter((x) => x.cut_from && x.cut_from.ref === e.id);
  const owner = new Map(linesOf(o).filter((x) => x.recording).map((x) => [x.recording.id, x]));
  const its = pieces.map((p) => ({ p, ln: owner.get(p.id) || null })).sort((a, b) => a.p.cut_from.in_s - b.p.cut_from.in_s);
  const record = recordOf(o.ctx, `library:${e.id}`, "Recording updated.");
  const head = [plainHead(nameOf(`library:${e.id}`), `library:${e.id}`), detailsOf(e, o, record),
    links([LINKS.recording.line, its.filter((x) => x.ln).map((x) => ref(`line:${x.ln.key}`, () => choose(x.p.cut_from.in_s, x.p.cut_from.out_s, x.ln.key))), "no line yet"])];
  if (record.cut) record.cut(); // the one of the page before
  record.touched = () => false;
  if (!f || !f.exists) return h("div", {}, head, h("p", { class: "red" }, "Its file is not there any more."), o.out);

  const audio = h("audio", { src: f.url, preload: "auto" });
  const box = h("div", { class: "rc-wave", attrs: { tabindex: "0", role: "group", "aria-label": "The recording. Press on something said to choose it; drag to choose any stretch." } });
  const inner = h("div", { class: "rc-inner" });
  const seen = h("div", { class: "rc-seen" });
  const marks = h("div", { class: "rc-marks" });
  const kept = h("div", { class: "tl-kept rc-kept", hidden: true });
  const line = h("div", { class: "tl-trimline", hidden: true, attrs: { "aria-hidden": "true" } });
  const grips = { in: grip("in", "Where the line starts"), out: grip("out", "Where the line ends") };
  const says = h("span", { class: "tl-trimsays", attrs: { "aria-live": "polite" } });
  let wave = null;
  let len = e.seconds || 0;
  let said = [];
  let raf = 0;
  let until = null;
  add(box, add(inner, kept, seen, marks, grips.in, grips.out, line));

  const width = () => Math.max(1, Math.round(box.clientWidth * R.zoom));
  const x = (s) => `${(s / len) * 100}%`;
  const at = (ev) => { const b = inner.getBoundingClientRect(); return clamp(((ev.clientX - b.left) / b.width) * len, 0, len); };
  const has = () => R.in !== null && R.out !== null;
  const why = () => (!has() ? "Choose a stretch of it first." : R.out - R.in < LEAST_S - 1e-6 ? `A line lasts at least ${LEAST_S} s.` : R.out - R.in > MOST_S + 1e-6 ? `A line lasts at most ${MOST_S} s: no model takes a longer sound.` : "");

  // ---- drawing
  function drawSeen() {
    if (!wave || !box.isConnected) return;
    const [w, v] = [width(), box.clientWidth];
    const from = box.scrollLeft / w;
    const loud = wave.peaks.reduce((m, p) => Math.max(m, p), 0);
    clear(seen).appendChild(drawWave(wave, from * len, Math.min(1, from + v / w) * len, v, { height: HIGH, gain: loud > 0 ? Math.min(20, 0.95 / loud) : 1 }));
    seen.style.left = `${box.scrollLeft}px`;
  }
  function layout() {
    inner.style.width = R.zoom === 1 ? "100%" : `${width()}px`;
    drawSeen();
  }
  function drawMarks() {
    if (!len) return;
    add(clear(marks), said.map((s) => h("i", { class: "rc-said", style: { left: x(s.in), width: x(s.out - s.in) } })),
      its.map(({ p, ln }) => h("button", { type: "button", class: "rc-piece", title: ln ? `${ln.who}: ${ln.text}` : "Cut, and no line has it now", style: { left: x(p.cut_from.in_s), width: x(p.cut_from.out_s - p.cut_from.in_s) },
        on: { pointerdown: (ev) => ev.stopPropagation(), click: () => choose(p.cut_from.in_s, p.cut_from.out_s, ln && ln.key) } }, h("span", { class: "truncate" }, ln ? ln.text : "no line"))));
  }
  function paint() {
    const on = has() && len > 0;
    kept.hidden = grips.in.hidden = grips.out.hidden = !on;
    if (on) {
      Object.assign(kept.style, { left: x(R.in), width: x(R.out - R.in) });
      for (const k of ["in", "out"]) {
        grips[k].style.left = x(R[k]);
        grips[k].setAttribute("aria-valuemax", String(tidy(len)));
        grips[k].setAttribute("aria-valuenow", String(tidy(R[k])));
        grips[k].setAttribute("aria-valuetext", `${tidy(R[k])} seconds into the recording`);
      }
    }
    for (const k of ["in", "out"]) if (document.activeElement !== secs[k]) secs[k].value = R[k] === null ? "" : String(round(R[k]));
    const s = on ? R.out - R.in : 0;
    says.textContent = !on ? (said.length ? "Press on something that is said, or drag over a stretch." : wave ? "Drag over the stretch that is the line." : "") : why() || `${round(s)} s${s < FILE_S ? ": silence is put behind it, since no model takes a sound under 2 s" : ""}`;
    playIt.disabled = !on;
  }
  function told() { paint(); toBar(); }
  function toBar() { const { says: now, cut } = barOf(); comes.textContent = now; o.bar({ cut }); }

  // ---- choosing
  function choose(a, b, key, { aloud = false } = {}) {
    R.in = tidy(clamp(a, 0, len || b));
    R.out = tidy(clamp(b, 0, len || b));
    if (key) { R.line = key; R.text = null; form(); }
    told();
    const [w, v] = [width(), box.clientWidth];
    const [l, r] = [(R.in / len) * w, (R.out / len) * w];
    if (l < box.scrollLeft || r > box.scrollLeft + v) box.scrollLeft = Math.max(0, l - v * 0.2);
    if (aloud) play(R.in, R.out);
  }
  /** What is said at a second of the recording; with `more`, together with what is chosen already. */
  function take(s, more) {
    const hit = said.find((y) => s >= y.in && s <= y.out);
    if (hit) return choose(more && has() ? Math.min(R.in, hit.in) : hit.in, more && has() ? Math.max(R.out, hit.out) : hit.out, null, { aloud: true });
    return play(s, null);
  }
  function drag(ev, move, tap) {
    if (ev.button !== 0) return;
    ev.preventDefault();
    const node = ev.currentTarget;
    const was = [R.in, R.out];
    let far = false;
    try { node.setPointerCapture(ev.pointerId); } catch { /* the drag then ends where the pointer leaves */ }
    const go = (m) => { if (!far && Math.abs(m.clientX - ev.clientX) < 3) return; far = true; move(at(m)); paint(); };
    const end = (keep) => () => {
      for (const [k, fn] of Object.entries(on)) node.removeEventListener(k, fn);
      document.removeEventListener("keydown", esc, true);
      if (!keep) [R.in, R.out] = was;
      else if (!far && tap) return tap();
      return told();
    };
    const esc = (k) => { if (k.key === "Escape") { k.preventDefault(); k.stopPropagation(); end(false)(); } };
    const on = { pointermove: go, pointerup: end(true), pointercancel: end(false) };
    for (const [k, fn] of Object.entries(on)) node.addEventListener(k, fn);
    document.addEventListener("keydown", esc, true);
  }
  function put(k, s) {
    if (k === "in") R.in = tidy(clamp(s, 0, R.out - LEAST_S));
    else R.out = tidy(clamp(s, R.in + LEAST_S, len));
  }
  function grip(k, words) {
    const node = h("div", { class: `tl-grip ${k === "in" ? "from" : "to"}`, hidden: true, title: `${words}: drag it, or use the arrow keys`, attrs: { role: "slider", tabindex: "0", "aria-label": words, "aria-valuemin": "0" } });
    node.addEventListener("pointerdown", (ev) => { ev.stopPropagation(); node.focus({ preventScroll: true }); drag(ev, (s) => put(k, s)); });
    node.addEventListener("keydown", (ev) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[ev.key];
      if (!step || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      ev.preventDefault();
      ev.stopPropagation();
      put(k, R[k] + step * (ev.shiftKey ? 0.5 : 0.02));
      told();
    });
    return node;
  }
  box.addEventListener("pointerdown", (ev) => {
    if (!len || ev.offsetY > box.clientHeight) return; // its scroll bar
    const from = at(ev);
    drag(ev, (s) => { R.in = tidy(Math.min(from, s)); R.out = tidy(Math.max(from, s)); }, () => take(from, ev.shiftKey));
  });
  box.addEventListener("scroll", () => { R.left = box.scrollLeft; drawSeen(); });
  box.addEventListener("keydown", (ev) => { if (ev.key === " " && ev.target === box) { ev.preventDefault(); if (!audio.paused) audio.pause(); else if (has()) play(R.in, R.out); else play(0, null); } });

  // ---- hearing it
  function play(from, to) {
    audio.currentTime = from;
    until = to;
    audio.play().catch(() => {});
  }
  function follow() {
    cancelAnimationFrame(raf);
    if (!audio.isConnected) { audio.pause(); return; } // the page is gone
    if (until !== null && audio.currentTime >= until) { audio.pause(); until = null; }
    line.hidden = audio.paused || !len;
    if (!line.hidden) line.style.left = x(audio.currentTime);
    if (!audio.paused) raf = requestAnimationFrame(follow);
  }
  for (const k of ["play", "pause", "ended"]) audio.addEventListener(k, () => { relabel(whole, act(audio.paused ? "play_all" : "pause")); follow(); });
  audio.addEventListener("loadedmetadata", () => { if (!wave && audio.duration > 0 && Number.isFinite(audio.duration)) { len = audio.duration; drawMarks(); paint(); } });

  // ---- the row over the wave
  const number = (k) => h("input", { class: "input rc-secs", type: "number", step: "0.01", min: "0", attrs: { "aria-label": k === "in" ? "From, in seconds" : "To, in seconds" }, on: { change: () => {
    const v = Number(secs[k].value);
    if (secs[k].value === "" || !Number.isFinite(v)) return told();
    if (!has()) { R.in = k === "in" ? v : Math.max(0, v - 2); R.out = k === "in" ? Math.min(len, v + 2) : v; } else put(k, v);
    return told();
  } } });
  const secs = { in: number("in"), out: number("out") };
  const playIt = button(act("play_part"), { small: true, title: "The stretch that is chosen", onClick: () => play(R.in, R.out) });
  const whole = button(act("play_all"), { small: true, kind: "ghost", onClick: () => (audio.paused ? play(has() ? R.in : 0, null) : audio.pause()) });
  const zoom = (by) => { const mid = has() ? (R.in + R.out) / 2 / len : (box.scrollLeft + box.clientWidth / 2) / width(); R.zoom = by === 0 ? 1 : clamp(R.zoom * by, 1, Math.max(1, (len * 200) / Math.max(1, box.clientWidth))); layout(); box.scrollLeft = mid * width() - box.clientWidth / 2; drawSeen(); };
  const icons = h("span", { class: "row" }, [["zoom_out", 0.5], ["zoom_fit", 0], ["zoom_in", 2]].map(([k, by]) => button(act(k, k === "zoom_fit" ? "Fit all" : undefined), { small: true, kind: "ghost", onClick: () => zoom(by) })));

  // ---- whose line it is
  const who = h("div", { class: "rc-line" });
  const comes = h("p", { class: "small muted", attrs: { role: "status" } }); // what Cut Line makes now: on the page, so that the bar stays as it is
  function form() {
    const ln = lineChosen(R, o);
    const scenes = arr(o.model && o.model.scenes).filter((sc) => !o.film || !sc.film || sc.film === o.film);
    const all = linesOf(o);
    const option = (y) => { const is = (y.id && stateOf(`line:${y.key}`)) || "not_recorded"; return { value: y.key, lead: y.who || "nobody", words: y.text, said: STATES.line[is].words, mark: () => markOf("line", is, false) }; };
    const pick = listPick("Line", [{ value: NEW, words: "A new line" }, ...scenes.flatMap((sc) => {
      const mine = all.filter((y) => y.scene === sc.sid);
      const heard = mine.filter((y) => y.id && isIn(`line:${y.key}`, "recorded")).length;
      return mine.length ? [{ head: titleOf(`scene:${sc.sid}`), note: meter(heard, mine.length, `${heard} of ${mine.length} recorded`) }, ...mine.map(option)] : [];
    })], R.line, (key) => { R.line = key; R.text = null; R.picked = true; form(); told(); });
    const words = h("textarea", { class: "textarea", rows: 2, placeholder: "The words, as they are said in it", on: { input: () => { R.text = words.value; toBar(); } } });
    words.value = R.text === null ? (ln ? ln.text : "") : R.text;
    const names = [...arr(o.cast).map((c) => c.name), "narrator"];
    if (!R.who || !names.includes(R.who)) R.who = names[0];
    if (!scenes.some((sc) => sc.sid === R.scene)) R.scene = scenes.length ? scenes[0].sid : "";
    const speaker = h("select", { class: "select", on: { change: () => { R.who = speaker.value; R.picked = true; told(); } } }, names.map((n) => h("option", { value: n, selected: n === R.who }, n)));
    const scene = scenes.length ? h("select", { class: "select", on: { change: () => { R.scene = scene.value; R.picked = true; told(); } } }, scenes.map((sc) => h("option", { value: sc.sid, selected: sc.sid === R.scene }, titleOf(`scene:${sc.sid}`))))
      : h("p", { class: "muted" }, "The film has no scene yet: the first one is made with this line.");
    add(clear(who), h("h2", {}, "Whose line it is"), field("Line", pick.el), ln ? null : h("div", { class: "rc-two" }, field(fieldOf("line", "who").label, speaker), field("Scene", scene)), field(fieldOf("line", "text").label, words));
  }

  function barOf() {
    const ln = R.line === NEW ? null : linesOf(o).find((y) => y.key === R.line) || null;
    const text = (R.text === null ? (ln ? ln.text : "") : R.text).trim();
    const not = why() || (text ? "" : "Write the words that are said.");
    return { says: not || `${round(R.out - R.in)} s for ${ln && ln.id ? `${ln.who}'s line${ln.recording ? ", which has a recording: this one takes its place" : ""}` : "a new line"}.`, cut: { why: not, go: (ev) => save(ev, ln, text) } };
  }
  // the cut stands in the record too, for Cancel and for Ask AI; an Update never makes it
  record.touched = () => R.in !== null || R.text !== null || R.picked;
  record.cut = record.F.add({ label: "The cut", dirty: () => false, save: async () => null,
    reset: () => { Object.assign(R, NOTHING); form(); told(); },
    fields: () => {
      const ln = R.line === NEW ? null : linesOf(o).find((y) => y.key === R.line) || null;
      const say = (label, value) => ({ key: label, label, value: String(value), saved: "", changed: false });
      return [say("Cut from, in seconds", R.in === null ? "" : round(R.in)), say("Cut to, in seconds", R.out === null ? "" : round(R.out)), say("Line", ln ? `${ln.who}: ${ln.text}` : "A new line"),
        ...(ln ? [] : [say(fieldOf("line", "who").label, R.who), say("Scene", R.scene ? titleOf(`scene:${R.scene}`) : "")]), say("The words said in it", R.text === null ? (ln ? ln.text : "") : R.text)];
    } });

  async function save(ev, ln, text) {
    ev.currentTarget.disabled = true;
    const cut = { from: e.id, in: R.in, out: R.out };
    const name = ln ? ln.who : R.who;
    const res = await attempt(async () => {
      let sid = ln ? ln.scene : R.scene;
      if (!sid) {
        const made = await api.set(o.project, { op: "scene.add", sid: "s01", name: "Scene 1", ...(o.film ? { film: o.film } : {}) });
        sid = made.change.item.slice(6);
      }
      return api.set(o.project, ln && ln.id ? { op: "line.cut", scene: sid, id: ln.id, ...cut, ...(text !== ln.text ? { text } : {}) } : { op: "line.cut_new", scene: sid, who: name, text, ...cut });
    });
    if (!res) return void toBar();
    const done = R.out;
    const all = linesOf(o);
    const nth = ln ? all.findIndex((y) => y.key === ln.key) : -1;
    const next = ln ? all.slice(nth + 1).find((y) => !y.recording) : null;
    afterSave(o.ctx, res, `Cut. ${sentWith(res)}`);
    const more = said.find((y) => y.in >= done - 0.1);
    Object.assign(R, { in: more ? tidy(more.in) : null, out: more ? tidy(more.out) : null, line: next ? after(next, ln) : NEW, text: null, picked: false, scene: ln ? ln.scene : R.scene });
    await o.refresh();
    return null;
  }
  /** Where the next line stands once `was` is added: the script's lines that wait in its scene each move up by one. */
  function after(y, was) {
    const [sid, i] = y.key.split("|");
    return !was.id && !y.id && y.scene === was.scene ? `${sid}|${Number(i) - 1}` : y.key;
  }

  const rows = its.length ? [h("h2", {}, "Cut from it"), h("ul", { class: "rc-list" }, its.map(({ p, ln }) => h("li", { class: "row wrap" },
    button(act("play"), { small: true, kind: "ghost", title: "Play it", onClick: () => play(p.cut_from.in_s, p.cut_from.out_s) }),
    h("span", { class: "small muted mono" }, `${clock(p.cut_from.in_s)} to ${clock(p.cut_from.out_s)}`),
    ln ? [h("b", {}, ln.who), h("span", { class: "rc-words" }, ln.text)] : h("span", { class: "muted rc-words" }, "No line has it now."),
    button(act("write"), { small: true, title: "Choose it on the wave, then move its ends", onClick: () => { choose(p.cut_from.in_s, p.cut_from.out_s, ln && ln.key); box.scrollIntoView({ block: "center" }); } }))))] : null;

  form();
  told();
  waveFor(f.url, f.bytes, RATE).then((w) => {
    if (!box.isConnected) return;
    if (!w) { add(clear(seen), h("p", { class: "muted small" }, "This browser cannot draw this file. Say from and to in seconds instead.")); return paint(); }
    wave = w;
    len = w.dur;
    said = stretches(w);
    layout();
    box.scrollLeft = R.left;
    drawMarks();
    told();
  });
  new ResizeObserver(() => { if (box.isConnected) layout(); }).observe(box);
  return h("div", { class: "rc" }, head, audio,
    h("div", { class: "row wrap tl-trimhead" }, playIt, whole, says),
    box, h("div", { class: "row wrap rc-under" }, h("label", { class: "row small muted" }, "From", secs.in), h("label", { class: "row small muted" }, "to", secs.out, "seconds"), h("span", { class: "spacer" }), icons), o.out, who, comes, rows);
}
