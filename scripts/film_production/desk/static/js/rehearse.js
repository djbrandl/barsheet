// barsheet: a scene rehearsed before anything is filmed (#/p/<world>/f/<film>/storyboard/<scene>/rehearse). Each shot's picture is
// shown for as long as the shot is planned (or, once the scene was rehearsed in H3, the shot as it was played there), its lines are read out at their times, and what is said of its acting stands
// beside it. A shot is made longer or shorter by its right end, a line is moved by dragging it: each drop is one save, with
// its Undo, and what comes after moves along. Nothing is rendered, and nothing leaves this PC: a line with no recorded voice is
// read by a voice of Windows itself, never by one that the browser fetches. The whole film is the same player with its scenes one after
// the other on one clock: the bar sheet on the film's home (sheet.js), where a shot can be chosen, the clock counts in bars once the film
// has a tempo, and the videos made of the shots play too. What is changed there is changed in the scene it stands in.

import { act, icon } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, attempt, errorText, isTyping, promptDialog } from "./ui.js";
import { setBar, afterSave, note } from "./bar.js";
import { redraw } from "./thing.js";
import { titleOf, shortTitle, say } from "./names.js";
import { mark, stateWords } from "./kinds.js";
import { waveFor, drawWave } from "./wave.js";
import { voicesHere, readLine, stopReading } from "./speech.js";
import { stepHref } from "./nav.js";
import { volume, setLoud, wakeSound } from "./volume.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LABEL_W = 176; // as on the Cut page
const LEAST_S = 0.3; // the shortest a shot is dragged to
const SHEET_LABEL_W = 92;
const LEAST_PX = 24; // a second on the bar sheet, until the director sets another scale: a longer film scrolls
const MOST_PX = 240;
const ZOOM_STEP = 1.5;
const THUMB_PX = 48; // a shot as wide as this shows its picture on the bar sheet
const WAVE_MAX_BYTES = 60 * 1024 * 1024; // a larger file is a plain block, as on Cut
const KEYS_MS = 700;
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const tenth = (x) => Math.round(x * 10) / 10;
const secs = (x) => `${Math.round(x * 100) / 100} s`;

/** A film's tempo on the clock: {bar_s, per (beats in a bar), beat_s}; null with none, and the clock counts seconds. */
export function tempoOf({ bar_s, bpm, meter }) {
  if (!(bar_s > 0)) return null;
  const m = /^(\d+)\s*\/\s*\d+$/.exec(meter || "");
  const per = Math.max(1, m ? Number(m[1]) : bpm > 0 ? Math.round((bar_s * bpm) / 60) : 1);
  return { bar_s, per, beat_s: bar_s / per };
}
/** "Bar 3 \u00b7 Beat 2" at a moment; one saved a thousandth short of its beat is on it. */
export function barBeat(T, t) {
  const n = Math.floor(t / T.beat_s + 0.003);
  return `Bar ${Math.floor(n / T.per) + 1} \u00b7 Beat ${(n % T.per) + 1}`;
}
const thousandth = (x) => Math.round(x * 1000) / 1000;
/** The beat nearest to a moment. */
export const onBeat = (T, t) => thousandth(Math.round(t / T.beat_s) * T.beat_s);


/** The shots' places when one of them lasts another time: the ones after it move along. */
export function stretched(shots, id, length) {
  let by = 0;
  return shots.map((s) => {
    const own = s.id === id ? length - (s.end_s - s.start_s) : 0;
    const out = { ...s, start_s: s.start_s + by, end_s: s.end_s + by + own };
    by += own;
    return out;
  });
}

/**
 * host: {ctx(), film, panel(shot) -> the shot's own fields, facts(shot id): what they are made of, bar(): what else the bar holds}.
 * Of the bar sheet, host.whole and host.sheet: {ctx(), film, side, cards: nodes beside the picture, and in place of the strip while no shot has a
 * time; read(D): the clock was read, chose(shot id or null), line(a line that was pressed and not dragged, or null: let go of),
 * add(scene id): a shot at the end of that scene}. The bar is its page's own.
 * {el, update(scene): read it again; null, with host.whole: the whole film, stop(): silence, and the keys let go, choose(shot id or null), seek(seconds), data(),
 *  says(): what the clock says, items(): the rows of More that act on this moment}.
 */
export function rehearsal(host) {
  const R = { under: new Map(), music: true, t: 0, t0: 0, p0: 0, playing: false, raf: 0, D: null, T: null, chosen: null, want: null, waves: new Map(), sid: null, seq: 0, aloud: true, loop: false, fired: new Set(), sounds: new Map(), show: null, asked: false, drag: null, dead: false, timer: 0 };
  const img = h("img", { class: "tl-still on", alt: "" });
  const card = h("div", { class: "rh-card" });
  const caption = h("div", { class: "rh-caption", attrs: { "aria-live": "off" } });
  const labelW = host.sheet ? SHEET_LABEL_W : LABEL_W;
  const films = [0, 1].map(() => h("video", { class: "tl-video", preload: "auto", playsinline: true })); // the other one has the next file ready
  let film = films[0];
  const monitor = h("div", { class: "tl-monitor" }, img, films, card, caption);
  const now = h("div", { class: "tl-now" });
  const tc = h("span", { class: "tl-tc mono" });
  const total = h("span", { class: "faint small" });
  const songVol = h("span", { class: "bs-vol" });
  const playBtn = button(act("play"), { small: true, kind: "small tl-playbtn", onClick: () => toggle() });
  const loopBtn = button(act("loop", "Loop This Shot"), { small: true, onClick: () => { R.loop = !R.loop; press(); } });
  const aloudBtn = button(act("unmute", "Read the Lines"), { small: true, onClick: () => { R.aloud = !R.aloud; if (!R.aloud) quiet(); press(); } });
  const musicBtn = button("Music and Effects", { small: true, onClick: () => { R.music = !R.music; if (!R.music) hush(); press(); } });
  const show = (what) => { if (R.playing) pause(); R.show = what; R.asked = true; shown = null; press(); paint(); };
  const vidBtn = button("Videos", { small: true, title: "Each shot as it came in the version on the cut, else in its newest one; a shot with none shows its picture", onClick: () => show("take") });
  const picBtn = button("Pictures", { small: true, onClick: () => show("pictures") });
  const actBtn = button("H3 Rehearsal", { small: true, title: "Each shot as it came in the newest H3 rehearsal, cut to the length it has now", onClick: () => show("played") });
  const which = h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "What is shown" } }, host.sheet ? vidBtn : null, picBtn, actBtn);
  const facts = h("div", { class: "rh-facts" });
  const panel = h("div", {});
  const playhead = h("div", { class: "tl-playhead", attrs: { "aria-hidden": "true" } });
  const body = h("div", { class: "tl-body" });
  const lanes = h("div", { class: "tl-lanes" }, h("div", { class: "tl-rows" }, body, playhead));
  const transport = h("div", { class: "row wrap tl-transport" }, playBtn,
    button(act("to_start", "To Start"), { small: true, onClick: () => seek(0) }), tc, total, loopBtn, aloudBtn, musicBtn, songVol, which,
    host.sheet ? h("div", { class: "row tl-zoom" }, h("span", { class: "faint small" }, "Zoom"), h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "Zoom" } },
      button(act("zoom_out", "Out"), { small: true, onClick: () => zoomTo(zoom() / ZOOM_STEP) }),
      button(act("zoom_in", "In"), { small: true, onClick: () => zoomTo(zoom() * ZOOM_STEP) }),
      button(act("zoom_fit", "Whole Film"), { small: true, onClick: () => zoomTo("fit") }))) : null);
  const stage = h("div", { class: "tl-stage" }, monitor, now);
  if (host.sheet) host.cards.hidden = true; // until the film is read
  const el = host.sheet ? h("div", { class: "bs" }, h("div", { class: "bs-top" }, stage, host.side), transport, host.cards, lanes)
    : h("div", { class: "tl-view" },
      h("div", { class: "tl-top" }, h("div", { class: "col-p tl-watch" }, stage), h("div", { class: "col-p tl-facts" }, facts, panel)),
      h("div", { class: "tl-low" }, h("div", { class: "row wrap tl-run" }, transport), lanes));

  const length = () => (R.D ? R.D.length_s : 0);
  /** How much time the lanes show: a line said past the last shot is still seen there, and can be taken back. */
  const span = () => Math.max(length(), ...arr(R.D && R.D.lines).map((ln) => ln.at_s + ln.len_s), 1);
  const fit = () => ((lanes.clientWidth || 900) - labelW - 16) / span();
  /** Pixels a second. A rehearsal shows the whole of its clock; the bar sheet a scale shots can be read at, or the one chosen (R.z: a number, or "fit"). */
  const zoom = () => (!host.sheet || R.z === "fit" ? fit() : R.z || Math.max(LEAST_PX, fit()));
  const zoomTo = (z) => { R.z = z === "fit" || z <= fit() ? "fit" : Math.min(MOST_PX, z); draw(); paint(); follow(); };
  const time = () => (R.playing ? R.t0 + (performance.now() - R.p0) / 1000 : R.t);
  const shotAt = (t) => arr(R.D && R.D.shots).find((s) => t >= s.start_s - 1e-6 && t < s.end_s - 1e-6) || arr(R.D && R.D.shots).at(-1) || null;
  const lasts = (ln) => { if (ln.timed) return ln.len_s; const s = ln.sound && R.sounds.get(ln.sound.url); return s && s.duration > 0 ? s.duration - ln.in_s : ln.len_s; };

  /** A scene's place on this clock: {start_s, length_s}. */
  const sceneAt = (id) => arr(R.D && R.D.scenes).find((x) => x.id === id) || { start_s: 0, length_s: length() };

  const there = (x) => (x && x.file && x.file.exists ? x : null);
  const some = (what) => arr(R.D && R.D.shots).some((s) => there(s[what]));
  /** The version that shows a shot, when that is what is asked for: its take's, or its H3 rehearsal's. */
  const acting = (s) => (s && R.show !== "pictures" ? there(s[R.show]) : null);
  /** The same at a moment: a version on the cut that ends before its shot does shows nothing of what was cut away. */
  const actingAt = (s, t) => { const on = acting(s); return on && !(R.show === "take" && t - s.start_s >= on.out_s - on.in_s - 0.001) ? on : null; };
  /** Whether the version that shows a line's shot says it: it was sent the line, and what plays of its file holds that moment. */
  function saidThere(ln) {
    const on = acting(R.D.shots.find((s) => s.id === ln.shot));
    const at = on && ln.said_in ? ln.said_in[R.show] : null;
    const long = on && (films.find((v) => v.dataset.url === on.file.url) || {}).duration;
    return typeof at === "number" && !(long > 0 && at >= long - 0.05);
  }

  // ------------------------------------------------------------------- what is said
  function quiet() {
    stopReading();
    for (const a of R.sounds.values()) a.pause();
    for (const v of films) v.pause();
  }
  const hush = () => { for (const a of R.under.values()) a.pause(); };

  /** The sounds laid under it stand where the clock is. */
  function under(t) {
    for (const [x, a] of R.under) {
      const want = x.in_s + (t - x.at_s);
      const on = R.playing && R.music && t >= x.at_s && t < x.end_s && !(a.duration > 0 && want >= a.duration - (x.trim_end_s || 0));
      if (!on) { if (!a.paused) a.pause(); continue; }
      if (Math.abs(a.currentTime - want) > 0.25 && !a.seeking) a.currentTime = want;
      if (a.paused) a.play().catch(() => {});
    }
  }

  function speak(ln, late) {
    if (!R.aloud) return;
    const a = ln.sound && R.sounds.get(ln.sound.url); // none for a recording whose file is gone
    if (a) {
      a.currentTime = ln.in_s + late;
      a.play().catch(() => {});
      return;
    }
    readLine(ln, R.D.lines.map((x) => x.who), late);
  }

  // ------------------------------------------------------------------- the clock
  function play() {
    if (R.playing || !(length() > 0)) return;
    if (R.t >= length() - 0.02) R.t = 0;
    wakeSound();
    R.t0 = R.t;
    R.p0 = performance.now();
    R.playing = true;
    R.fired = new Set(R.D.lines.filter((ln) => ln.at_s < R.t - 1e-6 && !ln.sound).map((ln) => ln.at_s + ln.text));
    press();
    tick();
  }

  function pause() {
    R.t = clamp(time(), 0, length());
    R.playing = false;
    cancelAnimationFrame(R.raf);
    quiet();
    hush();
    press();
    paint();
  }
  const toggle = () => (R.playing ? pause() : play());

  function seek(t) {
    const on = R.playing;
    if (on) pause();
    R.t = clamp(t, 0, length());
    if (on && R.t < length() - 0.02) play();
    paint();
  }

  function tick() {
    if (!R.playing || R.dead) return;
    const t = time();
    if (R.loop) {
      const s = R.D.shots.find((x) => x.id === R.looped);
      if (s && t >= s.end_s - 0.01) return void seek(s.start_s);
    }
    if (t >= length()) {
      R.t0 = length();
      R.p0 = performance.now();
      return void pause();
    }
    for (const ln of R.D.lines) {
      const key = ln.at_s + ln.text;
      if (R.fired.has(key) || t < ln.at_s || t >= ln.at_s + lasts(ln)) continue;
      R.fired.add(key);
      if (!saidThere(ln)) speak(ln, t - ln.at_s);
    }
    under(t);
    paint();
    follow();
    R.raf = requestAnimationFrame(tick);
  }

  /** A clock that is longer than the page keeps its playhead in sight. */
  function follow() {
    const x = labelW + time() * zoom();
    if (x > lanes.scrollLeft + lanes.clientWidth - 40 || x < lanes.scrollLeft + labelW) lanes.scrollLeft = Math.max(0, x - labelW - 40);
  }

  // ------------------------------------------------------------------- what is seen
  function press() {
    const s = shotAt(R.t);
    R.looped = R.loop && s ? s.id : null;
    playBtn.replaceChildren(...button(act(R.playing ? "pause" : "play")).childNodes);
    const [taken, played] = [Boolean(host.sheet) && some("take"), some("played")];
    which.hidden = !taken && !played;
    vidBtn.hidden = !taken;
    actBtn.hidden = !played;
    for (const [b, what] of [[vidBtn, "take"], [picBtn, "pictures"], [actBtn, "played"]]) b.setAttribute("aria-pressed", String(R.show === what));
    for (const v of films) v.muted = !R.aloud;
    playBtn.disabled = !(length() > 0);
    loopBtn.setAttribute("aria-pressed", String(R.loop));
    aloudBtn.setAttribute("aria-pressed", String(R.aloud));
    musicBtn.hidden = !R.under.size;
    musicBtn.setAttribute("aria-pressed", String(R.music));
    aloudBtn.title = voicesHere().length ? "A recorded line is played; the others are read by a voice of this PC" : "This PC has no voice to read with: only recorded lines are heard";
  }

  /** The version stands where the clock is: from the shot's start in its file, and on its last frame when the shot lasts longer now. */
  function playAlong(on, s, t) {
    load(on.file.url);
    setLoud(film, R.trying && R.trying.url === on.file.url ? R.trying.db : on.gain_db, on.mute);
    const next = Math.min(R.show === "take" ? on.out_s : Math.min(...R.D.shots.map(acting).filter((x) => x && x.file.url === on.file.url && x.in_s > on.in_s + 0.01).map((x) => x.in_s)), film.duration || Infinity);
    const want = Math.min(on.in_s + (t - s.start_s), next - 0.05);
    const ended = want >= next - 0.06;
    if (Math.abs(film.currentTime - want) > (R.playing && !ended ? 0.25 : 0.02) && !film.seeking) film.currentTime = want;
    if (R.playing && !ended) { if (film.paused) film.play().catch(() => {}); } else if (!film.paused) film.pause();
    const after = acting(R.D.shots.find((x) => x.start_s > s.start_s && acting(x) && acting(x).file.url !== on.file.url));
    const spare = films.find((v) => v !== film);
    if (after && spare.dataset.url !== after.file.url) fetchInto(spare, after.file.url, after.in_s);
  }
  function fetchInto(v, url, at = 0) {
    v.dataset.url = url;
    v.src = url;
    if (at) v.addEventListener("loadedmetadata", () => { if (v !== film && v.dataset.url === url) v.currentTime = at; }, { once: true });
  }
  /** `film` is the one that has this file; the next one was fetched ahead, so a cut from file to file shows no gap. */
  function load(url) {
    if (film.dataset.url === url) return;
    const other = films.find((v) => v !== film);
    if (other.dataset.url !== url) fetchInto(other, url);
    film.pause();
    film.classList.remove("on");
    film = other;
    film.classList.add("on");
  }

  let shown = null;
  function paint() {
    if (!R.D) return;
    const t = clamp(time(), 0, length());
    const s = shotAt(t);
    tc.textContent = R.T ? `${barBeat(R.T, t)} \u00b7 ${fmt.tc(t).slice(0, -1)}` : fmt.tc(t);
    playhead.style.left = `${labelW + t * zoom()}px`;
    const said = R.D.lines.filter((ln) => t >= ln.at_s && t < ln.at_s + lasts(ln));
    const words = said.map((ln) => `${ln.who ? `${ln.who}: ` : ""}${ln.text}`).join("\n");
    if (caption.textContent !== words) caption.textContent = words;
    const on = actingAt(s, t);
    if (on) playAlong(on, s, t);
    const key = s ? JSON.stringify([s.id, s.picture && s.picture.url, s.action, on]) : "";
    if (key === shown) return;
    shown = key;
    const pic = s && s.picture && s.picture.exists !== false && s.picture.kind === "image" ? s.picture.url : null;
    if (!on) film.pause();
    film.classList.toggle("on", !!on);
    img.hidden = !pic || !!on;
    if (pic) img.src = pic;
    card.hidden = !!pic || !!on;
    clear(card);
    if (!pic) add(card, s ? [h("b", {}, titleOf(`shot:${s.id}`)), h("p", {}, s.action || "It does not say yet what happens.")] : "This scene has no shots with a time yet.");
    now.textContent = s ? `${host.whole ? `${titleOf(`scene:${s.scene}`)}. ` : ""}${titleOf(`shot:${s.id}`)}${on ? `, as in ${titleOf(`take:${on.job}/${on.n}`)}` : pic ? (s.rough ? ", a rough still" : "") : ". It has no picture yet"}` : "";
    if (host.sheet) return; // what is chosen there does not follow the clock
    drawPanel(s);
    for (const b of body.querySelectorAll(".tl-shot")) b.classList.toggle("selected", !!s && b.dataset.id === s.id);
  }

  function drawPanel(s) {
    if (R.playing && panel.contains(document.activeElement)) return; // somebody is writing there
    redraw(panel, [s && host.facts(s.id)], () => (s ? host.panel(s) : null));
  }

  /** What the clock says of the timing, each a way to its moment; null when it says nothing. */
  function says() {
    const D = R.D;
    const where = (x) => [host.whole ? shortTitle(`scene:${x.scene}`) : "", x.shot ? shortTitle(`shot:${x.shot}`) : host.whole ? "" : fmt.tc(x.at_s)].filter(Boolean).join(", ");
    return D && D.reading.length ? h("ul", { class: "rh-list" }, D.reading.map((x) => h("li", {}, h("button", { type: "button", class: "linkish", title: "Go to this moment", on: { click: () => seek(x.at_s) } }, `${where(x)}: `, say(x.words))))) : null;
  }

  function drawFacts() {
    const D = R.D;
    redraw(facts, [D.reading, D.scene, D.shots.map((s) => !!s.picture), D.lines.map((x) => [x.who, x.id, x.text])], () => [
      h("div", { class: "tl-facts-head" }, h("h1", { class: "th-name plain" }, "Rehearsal"), h("a", { class: "btn small ghost", href: stepHref(host.ctx().project, host.film, "storyboard", D.scene && D.scene.id) }, "Back to the Scene")),
      D.reading.length ? [h("h2", {}, "What the clock says"), says()]
        : D.shots.length ? h("p", { class: "muted" }, "Every line, pause and reaction has the time it needs. Whether it plays well is yours to see.") : null,
    ]);
  }

  // ------------------------------------------------------------------- what is chosen (the bar sheet)
  /** One shot, and the clock goes to its start; null: nothing. One that is not on the clock yet (just added) is chosen when it is. */
  function choose(id) {
    const s = id ? arr(R.D && R.D.shots).find((x) => x.id === id) : null;
    R.want = id && !s ? id : null;
    if (R.want) return;
    const was = R.chosen;
    R.chosen = s ? s.id : null;
    if (s) seek(s.start_s);
    light();
    if (R.chosen !== was) host.chose(R.chosen);
  }
  function light() {
    for (const b of body.querySelectorAll(".tl-shot")) {
      b.classList.toggle("selected", b.dataset.id === R.chosen);
      b.setAttribute("aria-pressed", String(b.dataset.id === R.chosen));
    }
  }
  if (host.sheet) lanes.addEventListener("click", (e) => { if (!e.target.closest(".tl-block, button, .tl-label, .tl-ruler")) { choose(null); if (host.line) host.line(null); } });

  /** How loud the film's song is, beside the press that turns the music off here (host.onSongVolume(dB) saves it). */
  function drawSongVolume() {
    const its = R.D.sounds.filter((x) => x.film_song);
    const sig = JSON.stringify(its.map((x) => [x.gain_db, x.mute, x.label]));
    if (!host.onSongVolume || songVol.dataset.sig === sig) return;
    songVol.dataset.sig = sig;
    songVol.hidden = !its.length;
    if (!its.length) return void songVol.replaceChildren();
    const held = songVol.contains(document.activeElement);
    const [x] = its;
    songVol.replaceChildren(h("span", { class: "faint small" }, "Song"), volume({ key: "song", of: "the song", value: x.gain_db, mute: x.mute, off: x.mute ? "The song is muted in the film. Unmute it on Cut." : "",
      hear: (db) => { for (const [y, a] of R.under) if (y.film_song) setLoud(a, db, y.mute); }, save: host.onSongVolume }));
    if (held) songVol.querySelector("input").focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------- the lanes
  function draw() {
    if (R.drag || !R.D) return;
    const D = R.D;
    const z = zoom();
    const width = span() * z;
    const box = (a, b) => ({ left: `${a * z}px`, width: `${Math.max(4, (b - a) * z)}px` });
    const row = (label, cls, kids) => h("div", { class: `tl-row ${cls}` }, h("div", { class: "tl-label" }, label), h("div", { class: "tl-track", style: { width: `${width}px` } }, kids));
    const every = [0.5, 1, 2, 5, 10, 30].find((x) => x * z >= 56) || 60;
    const ruler = R.T ? row("Bars", "tl-ruler bs-bars", bars(z)) : row("Seconds", "tl-ruler", Array.from({ length: Math.floor(D.length_s / every) + 1 }, (_, i) => h("span", { class: "tl-tick", style: { left: `${i * every * z}px` } }, h("span", { class: "tl-tick-label" }, `${i * every}`))));
    ruler.lastChild.addEventListener("pointerdown", (e) => scrub(e, ruler.lastChild));
    const held = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    const song = host.sheet ? D.sounds.filter((x) => x.film_song) : [];
    const others = D.sounds.filter((x) => !song.includes(x));
    body.replaceChildren(ruler,
      ...(song.length ? [row("Song", "bs-song", song.map((x) => songBlock(x, box, z)))] : []),
      ...(host.whole ? [row("Scenes", "rh-scenes", D.scenes.filter((x) => x.length_s).map((x) => h("button", { type: "button", class: "tl-block", style: box(x.start_s, x.start_s + x.length_s), title: `${titleOf(`scene:${x.id}`)}, ${secs(x.length_s)}`, on: { click: () => seek(x.start_s) } }, h("span", { class: "truncate" }, shortTitle(`scene:${x.id}`)))))] : []),
      host.sheet ? row("Shots", "tl-shots", [D.shots.map((s) => sheetShot(s, box, z)), D.scenes.filter((x) => x.length_s).map((x) => moreShots(x, z))]) : row("Shots", "tl-shots", D.shots.map((s) => h("div", { class: "tl-block tl-shot rh-shot", dataset: { id: s.id }, style: box(s.start_s, s.end_s), title: titleOf(`shot:${s.id}`), on: { click: () => seek(s.start_s) } },
        (s.end_s - s.start_s) * z > 110 && s.picture && s.picture.kind === "image" ? h("img", { class: "tl-shot-thumb", src: s.picture.url, alt: "" }) : null,
        h("span", { class: "tl-shot-text" }, h("span", { class: "truncate" }, shortTitle(`shot:${s.id}`)), h("span", { class: "faint truncate rh-len" }, secs(s.end_s - s.start_s) + (s.pause ? ", with a pause" : ""))),
        endGrip(s)))),
      row("Lines", "rh-lines", D.lines.length ? D.lines.map((ln, i) => lineBlock(ln, i, box)) : h("span", { class: "tl-lane-empty" }, `Nobody speaks in this ${host.whole ? "film" : "scene"}`)),
      ...(others.length ? [row("Music and effects", "rh-under", others.map((x) => h("div", { class: "tl-block", style: box(x.at_s, x.end_s), title: x.label || "" }, h("span", { class: "truncate" }, x.label || x.kind))))] : []));
    if (held) { const again = [...body.querySelectorAll("[data-key]")].find((x) => x.dataset.key === held); if (again) again.focus({ preventScroll: true }); }
    if (host.sheet) return void light();
    for (const b of body.querySelectorAll(".tl-shot")) { const s = shotAt(time()); b.classList.toggle("selected", !!s && b.dataset.id === s.id); }
  }

  /** A line at every bar and, where there is room, at every beat; a number at as many bars as can be read. */
  function bars(z) {
    const { bar_s, beat_s, per } = R.T;
    let every = 1;
    while (every * bar_s * z < 34) every *= 2;
    const beats = beat_s * z >= 7;
    return Array.from({ length: Math.floor(length() / bar_s + 0.003) + 1 }, (_, i) => [
      i % every && !beats ? null : h("span", { class: "tl-tick", style: { left: `${i * bar_s * z}px` } }, i % every ? null : h("span", { class: "tl-tick-label" }, String(i + 1))),
      beats ? Array.from({ length: per - 1 }, (__, k) => (i * bar_s + (k + 1) * beat_s < length() ? h("span", { class: "tl-tick beat", style: { left: `${(i * bar_s + (k + 1) * beat_s) * z}px` } }) : null)) : null]);
  }

  /** The song on its lane. Where the page has a press for it (host.onSong: another file in its place), the block is that press. */
  function songBlock(x, box, z) {
    const name = x.label || "The song";
    const go = host.onSong;
    const on = go ? { click: (e) => { e.stopPropagation(); go(); }, keydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); go(); } } } : {};
    return h("div", { class: `tl-block${go ? " bs-song-press" : ""}`, style: box(x.at_s, x.end_s), title: go ? `${name}. Press to replace the song.` : name,
      attrs: go ? { role: "button", tabindex: "0", "aria-label": `${name}. Replace Song` } : {}, on }, songWave(x, (x.end_s - x.at_s) * z));
  }

  /** How the song sounds where it is heard; its name while that is not read, and for a file too large to read. */
  function songWave(x, px) {
    const key = `${x.file.url}|${x.file.bytes}`;
    if (!R.waves.has(key) && x.file.url && x.file.bytes <= WAVE_MAX_BYTES) {
      R.waves.set(key, null);
      waveFor(x.file.url, x.file.bytes).then((w) => { R.waves.set(key, w); if (!R.dead) draw(); });
    }
    const wave = R.waves.get(key);
    return wave ? drawWave(wave, x.in_s, x.in_s + x.end_s - x.at_s, px) : h("span", { class: "truncate" }, x.label || "The song");
  }

  function sheetShot(s, box, z) {
    const key = `shot:${s.id}`;
    const pic = s.picture && s.picture.exists !== false && s.picture.kind === "image" ? s.picture.url : null;
    const b = h("div", { class: "tl-block tl-shot bs-shot", dataset: { id: s.id, key }, style: box(s.start_s, s.end_s), title: [titleOf(key), secs(s.end_s - s.start_s), stateWords(key), pic ? (s.rough ? "a rough still" : "") : "no picture yet"].filter(Boolean).join(", "),
      attrs: { tabindex: "0", role: "button", "aria-label": [titleOf(key), stateWords(key)].filter(Boolean).join(", ") }, on: { click: () => choose(s.id) } },
    h("span", { class: `bs-pic${pic ? "" : " none"}` }, pic && (s.end_s - s.start_s) * z >= THUMB_PX ? [h("img", { src: pic, alt: "", draggable: false }), s.rough ? h("span", { class: "bs-rough" }, "rough") : null] : null),
    h("span", { class: "bs-cap" }, mark(key), h("span", { class: "truncate" }, shortTitle(key)), h("span", { class: "faint rh-len" }, secs(s.end_s - s.start_s))),
    endGrip(s));
    b.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === b) { e.preventDefault(); e.stopPropagation(); choose(s.id); } });
    return b;
  }

  /** One more shot at the end of a scene: under its last one, for the next scene begins where that ends. */
  const moreShots = (x, z) => {
    const px = Math.min(58, x.length_s * z - 2);
    return h("button", { type: "button", class: "bs-more", style: { left: `${(x.start_s + x.length_s) * z - px}px`, width: `${px}px` }, title: `Add a shot at the end of ${titleOf(`scene:${x.id}`)}`, on: { click: () => host.add(x.id) } }, px < 50 ? "+" : "+ Shot");
  };

  function scrub(e, track) {
    if (e.button !== 0) return;
    e.preventDefault();
    const go = (ev) => seek((ev.clientX - track.getBoundingClientRect().left) / zoom());
    if (R.playing) pause();
    drag(e, track, go, () => {});
    go(e);
  }

  /** One hold of the pointer: move(event) while it lasts, done(kept) once; Escape lets go of it unchanged. */
  function drag(e, node, move, done) {
    try { node.setPointerCapture(e.pointerId); } catch { /* it ends where the pointer leaves */ }
    R.drag = node;
    const end = (kept) => {
      for (const [k, f] of Object.entries(on)) node.removeEventListener(k, f);
      document.removeEventListener("keydown", esc, true);
      if (R.drag !== node) return;
      R.drag = null;
      done(kept);
    };
    const esc = (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(false); } };
    const on = { pointermove: move, pointerup: () => end(true), pointercancel: () => end(false), lostpointercapture: () => end(true) };
    for (const [k, f] of Object.entries(on)) node.addEventListener(k, f);
    document.addEventListener("keydown", esc, true);
  }

  /** Something moved by the arrow keys: shown at once, saved when the keys rest. By a tenth of a second, or a beat; with Shift by five, or a bar. */
  function keysOn(node, step) {
    let by = 0;
    let timer = 0;
    const save = () => { clearTimeout(timer); timer = 0; const n = by; by = 0; if (n) step(n, true); };
    node.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: -0.1, ArrowRight: 0.1 }[e.key];
      if (!d || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      e.stopPropagation();
      by = R.T ? by + Math.sign(d) * R.T.beat_s * (e.shiftKey ? R.T.per : 1) : tenth(by + d * (e.shiftKey ? 5 : 1));
      step(by, false);
      clearTimeout(timer);
      timer = setTimeout(save, KEYS_MS);
    });
    node.addEventListener("blur", save);
  }

  function endGrip(s) {
    const was = host.sheet ? thousandth(s.end_s - s.start_s) : s.end_s - s.start_s;
    /** As long as that, to the beat its end is nearest to; free: to a hundredth. */
    const asLong = (len, free) => {
      if (free) return Math.max(LEAST_S, Math.round(len * 100) / 100);
      if (!R.T) return Math.max(LEAST_S, tenth(len));
      let end = onBeat(R.T, s.start_s + len);
      while (end - s.start_s < LEAST_S) end = onBeat(R.T, end + R.T.beat_s);
      return thousandth(end - s.start_s);
    };
    const g = h("div", { class: "tl-grip to rh-grip", title: `Drag it to make this shot longer or shorter${R.T ? ". It goes from beat to beat; hold Alt to set it freely" : ""}`, dataset: { key: `end:${s.id}` },
      attrs: { role: "slider", tabindex: "0", "aria-label": `How long ${titleOf(`shot:${s.id}`)} lasts`, "aria-valuemin": String(LEAST_S), "aria-valuenow": String(was), "aria-valuetext": `${was} seconds` } });
    const show = (len) => {
      const z = zoom();
      for (const x of stretched(R.D.shots, s.id, len)) {
        const b = body.querySelector(`.tl-shot[data-id="${CSS.escape(x.id)}"]`);
        b.style.left = `${x.start_s * z}px`;
        b.style.width = `${Math.max(4, (x.end_s - x.start_s) * z)}px`;
        if (x.id === s.id) b.querySelector(".rh-len").textContent = secs(len);
      }
    };
    const save = (len) => (Math.abs(len - was) < 0.005 ? draw() : write({ op: "shot.set", scene: s.scene, id: s.id, length: len }, `${titleOf(`shot:${s.id}`)} lasts ${secs(len)} now. What comes after it moved along.`));
    g.addEventListener("click", (e) => e.stopPropagation());
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || R.drag) return;
      e.preventDefault();
      e.stopPropagation();
      g.focus({ preventScroll: true });
      if (R.playing) pause();
      const z = zoom();
      let len = was;
      drag(e, g, (ev) => {
        if (R.T && len === was && Math.abs(ev.clientX - e.clientX) < 3) return; // held, not dragged: an end between two beats stays there
        len = asLong(was + (ev.clientX - e.clientX) / z, ev.altKey);
        show(len);
      }, (kept) => (kept ? save(len) : draw()));
    });
    keysOn(g, (by, done) => { const len = asLong(was + by, false); if (done) save(len); else show(len); });
    return g;
  }

  function lineBlock(ln, i, box) {
    const can = !!(ln.id || ln.who);
    const heard = !host.sheet || Boolean(ln.sound && ln.sound.exists);
    const b = h("div", { class: `tl-block rh-line${ln.placed ? "" : " guess"}${heard ? "" : " bare"}`, style: box(ln.at_s, ln.at_s + lasts(ln)), dataset: { key: `line:${i}` },
      title: `${ln.who || "Somebody"}: ${ln.text}\n${ln.placed ? `At ${fmt.tc(ln.at_s)}` : "Its time is not set: this is a guess"}. ${can ? "Drag it to move it." : "Add it as a line on Script, with who says it, to move it."}${heard ? "" : "\nNot recorded: a voice of this PC reads it."}`,
      attrs: { tabindex: "0", role: "button", "aria-label": `${ln.who || "Somebody"}: ${ln.text}, at ${secs(ln.at_s)}` } }, h("span", { class: "truncate" }, host.sheet && heard ? icon("start") : null, ln.who ? h("b", {}, `${ln.who} `) : null, ln.text));
    if (!can) return b;
    const S = sceneAt(ln.scene); // it stays in its scene, and its time is told by the scene's clock
    const open = () => { if (ln.id && host.line) { choose(null); host.line(ln); } }; // pressed, not dragged: its form, where the page has a place for it
    const within = (at) => clamp(at, S.start_s, S.start_s + S.length_s);
    const placed = (at, free) => within(!R.T ? tenth(at) : free ? Math.round(at * 100) / 100 : onBeat(R.T, at));
    const save = (at) => {
      if (Math.abs(at - ln.at_s) < 0.005) return void draw();
      const own = Math.round((at - S.start_s) * 1000) / 1000;
      write(ln.id ? { op: "line.set", scene: ln.scene, id: ln.id, at: own } : { op: "line.add", scene: ln.scene, who: ln.who, text: ln.text, at: own }, `It is said at ${fmt.tc(at)} now.`);
    };
    b.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || R.drag) return;
      e.preventDefault();
      b.focus({ preventScroll: true });
      if (R.playing) pause();
      const z = zoom();
      let at = ln.at_s;
      drag(e, b, (ev) => { if (Math.abs(ev.clientX - e.clientX) < 3 && at === ln.at_s) return; at = placed(ln.at_s + (ev.clientX - e.clientX) / z, ev.altKey); b.style.left = `${at * z}px`; }, (kept) => { if (kept && at !== ln.at_s) save(at); else { draw(); if (kept) { seek(ln.at_s); open(); } } });
    });
    keysOn(b, (by, done) => { const at = placed(ln.at_s + by, false); if (done) save(at); else b.style.left = `${at * zoom()}px`; });
    return b;
  }

  async function write(bodyOf, said) {
    const ctx = host.ctx();
    const res = await attempt(() => api.set(ctx.project, bodyOf));
    if (!res) return void draw();
    afterSave(ctx, res, said, { after: () => ctx.refreshAll() });
    await ctx.refreshAll().catch((e) => note(errorText(e)));
  }

  // ------------------------------------------------------------------- the bar
  async function noteHere() {
    if (R.playing) pause();
    const [t, s, project] = [R.t, shotAt(R.t), host.ctx().project];
    if (!s) return;
    const text = await promptDialog({ title: "Write a Note", label: `${titleOf(`shot:${s.id}`)}, ${secs(tenth(t - s.start_s))} in`, multiline: true, required: true, confirmLabel: "Add note" });
    if (typeof text !== "string") return;
    if (await attempt(() => api.note(project, { scope: s.id, text: `At ${secs(tenth(t - s.start_s))} into it: ${text}` }), "Note added. It stands on the shot.")) await host.ctx().refreshAll().catch(() => {});
  }

  function tell() {
    if (R.playing) pause();
    const s = shotAt(R.t);
    if (s) host.ctx().discuss(`shot:${s.id}`, titleOf(`shot:${s.id}`), { mode: "do", text: `Seen in the rehearsal${acting(s) ? ` (${titleOf(`take:${acting(s).job}/${acting(s).n}`)}${R.show === "played" ? ", by H3" : ""})` : ""}, ${secs(tenth(R.t - s.start_s))} into this shot: ` });
  }

  /** The request to mend the timing: what the clock says, scene by scene. */
  function mend() {
    const D = R.D;
    const of = D.scenes.map((x) => x.id).filter((id) => D.reading.some((x) => x.scene === id));
    const says = of.map((id) => `Scene ${id}:\n${D.reading.filter((x) => x.scene === id).map((x) => `- ${x.shot || x.line || "the scene"}: ${x.words}`).join("\n")}`).join("\n");
    const text = `Mend the timing of ${of.length === 1 ? `scene ${of[0]}` : `scenes ${of.join(", ")}`}. The rehearsal says:\n${says}\nChange the lengths of the shots (fp shot set --length) and the times of the lines (fp line set --at) so that every line, pause and reaction has its time, and say in one line each what you changed and why. Keep the lengths I set by hand, the order, the words and the prompts as they are. Start nothing.`;
    const [thread, title] = of.length === 1 ? [`scene:${of[0]}`, titleOf(`scene:${of[0]}`)] : ["project", "The world's conversation"];
    host.ctx().discuss(thread, title, { mode: "do", send: true, text });
  }

  /** What acts on this moment, as rows of More. */
  const items = () => (length() > 0 ? [[act("note", "Write a Note at This Moment"), noteHere], [act("ask", `Tell ${ai()} What You See`), tell],
    R.D.reading.length ? [act("write_ai", `Have ${ai()} Mend the Timing`), mend] : null] : []);

  function bar() {
    const D = R.D;
    const more = host.bar(D);
    setBar({
      state: `${D.shots.length} ${D.shots.length === 1 ? "shot" : "shots"}, ${secs(D.length_s)}`, what: "the rehearsal", main: more.main,
      others: [...arr(more.others), { label: act("ask", `Tell ${ai()} What You See`), onClick: tell }],
      more: [[act("note", "Write a Note at This Moment"), noteHere],
        D.reading.length ? [act("write_ai", `Have ${ai()} Mend the Timing`), mend] : null,
        ...arr(more.more)],
    });
  }

  // ------------------------------------------------------------------- keys, and coming and going
  function onKey(e) {
    if (R.dead || e.ctrlKey || e.metaKey || e.altKey || isTyping(e)) return;
    const over = document.getElementById("overlays");
    if (over && over.childElementCount) return;
    const d = { ArrowLeft: -0.1, ArrowRight: 0.1 }[e.key];
    if (e.key === " ") {
      const ctl = e.target && e.target.closest ? e.target.closest("button, a, summary") : null;
      if (ctl && ctl !== playBtn) return;
      if (!e.repeat) toggle();
    } else if (d) seek(time() + d * (e.shiftKey ? 5 : 1));
    else if (e.key === "Home") seek(0);
    else if (e.key === "Escape" && R.chosen && !e.defaultPrevented) choose(null);
    else return;
    e.preventDefault();
  }
  const onKeyUp = (e) => { if (e.key === " " && e.target === playBtn) e.preventDefault(); }; // the key has already played or paused
  const size = new ResizeObserver(() => { draw(); paint(); });
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", onKeyUp);
  size.observe(lanes);

  async function update(sid) {
    const seq = ++R.seq;
    let D;
    try {
      D = await api.rehearsal(host.ctx().project, sid, host.film);
    } catch (e) {
      if (!R.dead && seq === R.seq) now.textContent = errorText(e);
      return;
    }
    if (R.dead || seq !== R.seq) return;
    if (sid !== R.sid) { if (R.playing) pause(); R.t = 0; }
    R.sid = sid;
    R.D = D;
    R.trying = null;
    R.T = host.sheet ? tempoOf(D) : null;
    tc.classList.toggle("bars", Boolean(R.T));
    const [w, x] = String(D.aspect || "16:9").split(/[:/x]/).map(Number);
    const shape = w > 0 && x > 0 ? w / x : 16 / 9;
    monitor.style.aspectRatio = String(shape);
    if (host.sheet) monitor.style.width = `min(100%, calc(38vh * ${shape}))`; // as wide as its column, and never so high that the strip leaves the page
    total.textContent = `of ${fmt.tc(D.length_s)}`;
    for (const ln of D.lines) {
      if (!ln.sound || !ln.sound.exists || R.sounds.has(ln.sound.url)) continue;
      const a = h("audio", { preload: "auto", src: ln.sound.url });
      a.addEventListener("loadedmetadata", () => { if (!R.dead) { draw(); paint(); } });
      R.sounds.set(ln.sound.url, a);
    }
    const kept = new Map([...R.under].map(([x, a]) => [`${x.file.url} ${x.at_s}`, a]));
    R.under = new Map(D.sounds.map((x) => {
      const key = `${x.file.url} ${x.at_s}`;
      const a = kept.get(key) || h("audio", { preload: "auto", src: x.file.url });
      kept.delete(key);
      setLoud(a, x.gain_db, x.mute);
      return [x, a];
    }));
    for (const a of kept.values()) a.pause();
    drawSongVolume();
    if (host.sheet ? !R.asked : R.show === null) R.show = host.sheet ? (some("take") ? "take" : "pictures") : some("played") ? "played" : "pictures";
    if (R.t > D.length_s) seek(D.length_s);
    shown = null;
    if (!host.sheet) drawFacts();
    else {
      for (const [x, off] of [[stage, !length()], [transport, !length()], [lanes, !length()], [host.cards, length() > 0]]) x.hidden = off;
      el.classList.toggle("bs-empty", !length());
    }
    draw();
    press();
    paint();
    if (!host.sheet) return void bar();
    const on = (id) => D.shots.some((s) => s.id === id);
    if (R.want && on(R.want)) choose(R.want); // the one that was added came
    else if (R.chosen && !on(R.chosen)) choose(null);
    host.read(D);
  }

  function stop() {
    R.dead = true;
    R.playing = false;
    cancelAnimationFrame(R.raf);
    quiet();
    hush();
    size.disconnect();
    document.removeEventListener("keydown", onKey);
    document.removeEventListener("keyup", onKeyUp);
  }

  /** A take's own sound at so many dB while its slider is dragged, until the film is read again with what was saved. */
  const hearTake = (take, db) => { const s = R.D && R.D.shots.find((x) => x.take && `${x.take.job}/${x.take.n}` === take); if (!s) return; R.trying = { url: s.take.file.url, db }; if (film.dataset.url === s.take.file.url) setLoud(film, db, s.take.mute); };
  return { el, update, stop, choose, seek, says, items, hearTake, data: () => R.D };
}
