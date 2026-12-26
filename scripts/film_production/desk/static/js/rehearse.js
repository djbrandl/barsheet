// barsheet: a scene rehearsed before anything is filmed (#/p/<world>/f/<film>/storyboard/<scene>/rehearse). Each shot's picture is
// shown for as long as the shot is planned (or, once the scene was rehearsed in H3, the shot as it was played there), its lines are read out at their times, and what is said of its acting stands
// beside it. A shot is made longer or shorter by its right end, a line is moved by dragging it: each drop is one save, with
// its Undo, and what comes after moves along. Nothing is rendered, and nothing leaves this PC: a line with no recorded voice is
// read by a voice of Windows itself, never by one that the browser fetches.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, attempt, errorText, isTyping, promptDialog } from "./ui.js";
import { setBar, afterSave, note } from "./bar.js";
import { redraw } from "./thing.js";
import { titleOf, shortTitle, say } from "./names.js";
import { stepHref } from "./nav.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LABEL_W = 176; // as on the Cut page
const LEAST_S = 0.3; // the shortest a shot is dragged to
const KEYS_MS = 700;
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const tenth = (x) => Math.round(x * 10) / 10;
const secs = (x) => `${Math.round(x * 100) / 100} s`;

/** Voices that are on this PC: words read by another would be sent to its maker. */
const voicesHere = () => (window.speechSynthesis ? speechSynthesis.getVoices().filter((v) => v.localService) : []);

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
 * {el, update(scene): read it again, stop(): silence, and the keys let go}.
 */
export function rehearsal(host) {
  const R = { t: 0, t0: 0, p0: 0, playing: false, raf: 0, D: null, sid: null, seq: 0, aloud: true, loop: false, fired: new Set(), sounds: new Map(), acted: null, drag: null, dead: false, timer: 0 };
  const img = h("img", { class: "tl-still on", alt: "" });
  const card = h("div", { class: "rh-card" });
  const caption = h("div", { class: "rh-caption", attrs: { "aria-live": "off" } });
  const film = h("video", { class: "tl-video", preload: "auto", playsinline: true });
  const monitor = h("div", { class: "tl-monitor" }, img, film, card, caption);
  const now = h("div", { class: "tl-now" });
  const tc = h("span", { class: "tl-tc mono" });
  const total = h("span", { class: "faint small" });
  const playBtn = button(act("play"), { small: true, kind: "small tl-playbtn", onClick: () => toggle() });
  const loopBtn = button(act("loop", "Loop this shot"), { small: true, onClick: () => { R.loop = !R.loop; press(); } });
  const aloudBtn = button(act("unmute", "Read the lines"), { small: true, onClick: () => { R.aloud = !R.aloud; if (!R.aloud) quiet(); press(); } });
  const show = (acted) => { if (R.playing) pause(); R.acted = acted; shown = null; press(); paint(); };
  const picBtn = button("Pictures", { small: true, onClick: () => show(false) });
  const actBtn = button("H3 rehearsal", { small: true, title: "Each shot as it came in the newest H3 rehearsal, cut to the length it has now", onClick: () => show(true) });
  const which = h("div", { class: "tl-seg", attrs: { role: "group", "aria-label": "What is shown" } }, picBtn, actBtn);
  const facts = h("div", { class: "rh-facts" });
  const panel = h("div", {});
  const playhead = h("div", { class: "tl-playhead", attrs: { "aria-hidden": "true" } });
  const body = h("div", { class: "tl-body" });
  const lanes = h("div", { class: "tl-lanes" }, h("div", { class: "tl-rows" }, body, playhead));
  const el = h("div", { class: "tl-view" },
    h("div", { class: "tl-top" }, h("div", { class: "col-p tl-watch" }, h("div", { class: "tl-stage" }, monitor, now)), h("div", { class: "col-p tl-facts" }, facts, panel)),
    h("div", { class: "tl-low" }, h("div", { class: "row wrap tl-run" }, h("div", { class: "row wrap tl-transport" }, playBtn,
      button(act("to_start", "To start"), { small: true, onClick: () => seek(0) }), tc, total, loopBtn, aloudBtn, which)), lanes));

  const length = () => (R.D ? R.D.length_s : 0);
  const zoom = () => Math.max(20, (lanes.clientWidth || 900) - LABEL_W - 16) / Math.max(length(), 1);
  const time = () => (R.playing ? R.t0 + (performance.now() - R.p0) / 1000 : R.t);
  const shotAt = (t) => arr(R.D && R.D.shots).find((s) => t >= s.start_s - 1e-6 && t < s.end_s - 1e-6) || arr(R.D && R.D.shots).at(-1) || null;
  const lasts = (ln) => { if (ln.timed) return ln.len_s; const s = ln.sound && R.sounds.get(ln.sound.url); return s && s.duration > 0 ? s.duration - ln.in_s : ln.len_s; };

  /** The rehearsal take that shows a shot, when that is what is asked for. */
  const acting = (s) => (R.acted && s && s.played && s.played.file && s.played.file.exists ? s.played : null);

  // ------------------------------------------------------------------- what is said
  function quiet() {
    if (window.speechSynthesis) speechSynthesis.cancel();
    for (const a of R.sounds.values()) a.pause();
    film.pause();
  }

  function speak(ln, late) {
    if (!R.aloud) return;
    if (ln.sound) {
      const a = R.sounds.get(ln.sound.url);
      if (!a) return;
      a.currentTime = ln.in_s + late;
      a.play().catch(() => {});
      return;
    }
    const have = voicesHere();
    if (!have.length || late > 0.3) return; // a line is not begun in its middle
    const words = new SpeechSynthesisUtterance(ln.text);
    const who = [...new Set(R.D.lines.map((x) => x.who))].indexOf(ln.who);
    words.voice = have[Math.max(0, who) % have.length];
    words.lang = words.voice.lang;
    speechSynthesis.speak(words);
  }

  // ------------------------------------------------------------------- the clock
  function play() {
    if (R.playing || !(length() > 0)) return;
    if (R.t >= length() - 0.02) R.t = 0;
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
      if (!acting(shotAt(t))) speak(ln, t - ln.at_s); // a take says its own lines
    }
    paint();
    R.raf = requestAnimationFrame(tick);
  }

  // ------------------------------------------------------------------- what is seen
  function press() {
    const s = shotAt(R.t);
    R.looped = R.loop && s ? s.id : null;
    playBtn.replaceChildren(...button(act(R.playing ? "pause" : "play")).childNodes);
    which.hidden = !(R.D && R.D.shots.some((x) => x.played && x.played.file && x.played.file.exists));
    picBtn.setAttribute("aria-pressed", String(!R.acted));
    actBtn.setAttribute("aria-pressed", String(!!R.acted));
    film.muted = !R.aloud;
    playBtn.disabled = !(length() > 0);
    loopBtn.setAttribute("aria-pressed", String(R.loop));
    aloudBtn.setAttribute("aria-pressed", String(R.aloud));
    aloudBtn.title = voicesHere().length ? "A recorded line is played; the others are read by a voice of this PC" : "This PC has no voice to read with: only recorded lines are heard";
  }

  /** The take stands where the clock is: from the shot's start in its file, and on its last frame when the shot lasts longer now. */
  function follow(on, s, t) {
    if (R.src !== on.file.url) { R.src = on.file.url; film.src = on.file.url; }
    const next = Math.min(...R.D.shots.filter((x) => acting(x) && x.played.file.url === on.file.url && x.played.in_s > on.in_s + 0.01).map((x) => x.played.in_s), film.duration || Infinity);
    const want = Math.min(on.in_s + (t - s.start_s), next - 0.05);
    const ended = want >= next - 0.06;
    if (Math.abs(film.currentTime - want) > (R.playing && !ended ? 0.25 : 0.02) && !film.seeking) film.currentTime = want;
    if (R.playing && !ended) { if (film.paused) film.play().catch(() => {}); } else if (!film.paused) film.pause();
  }

  let shown = null;
  function paint() {
    if (!R.D) return;
    const t = clamp(time(), 0, length());
    const s = shotAt(t);
    tc.textContent = fmt.tc(t);
    playhead.style.left = `${LABEL_W + t * zoom()}px`;
    const said = R.D.lines.filter((ln) => t >= ln.at_s && t < ln.at_s + lasts(ln));
    const words = said.map((ln) => `${ln.who ? `${ln.who}: ` : ""}${ln.text}`).join("\n");
    if (caption.textContent !== words) caption.textContent = words;
    const on = acting(s);
    if (on) follow(on, s, t);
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
    now.textContent = s ? `${titleOf(`shot:${s.id}`)}${on ? `, as in ${titleOf(`take:${on.job}/${on.n}`)}` : pic ? "" : ". It has no picture yet"}` : "";
    drawPanel(s);
    for (const b of body.querySelectorAll(".tl-shot")) b.classList.toggle("selected", !!s && b.dataset.id === s.id);
  }

  function drawPanel(s) {
    if (R.playing && panel.contains(document.activeElement)) return; // somebody is writing there
    redraw(panel, [s && host.facts(s.id)], () => (s ? host.panel(s) : null));
  }

  function drawFacts() {
    const D = R.D;
    redraw(facts, [D.reading, D.scene, D.lines.map((x) => [x.who, x.id, x.text])], () => [
      h("div", { class: "tl-facts-head" }, h("h1", { class: "th-name plain" }, "Rehearsal"), h("a", { class: "btn small ghost", href: stepHref(host.ctx().project, host.film, "storyboard", D.scene.id) }, "Back to the scene")),
      D.reading.length ? [h("h2", {}, "What the clock says"), h("ul", { class: "rh-list" }, D.reading.map((x) => h("li", {}, h("button", { type: "button", class: "linkish", title: "Go to this moment", on: { click: () => seek(x.at_s) } }, x.shot ? `${shortTitle(`shot:${x.shot}`)}: ` : `${fmt.tc(x.at_s)}: `, say(x.words)))))]
        : D.shots.length ? h("p", { class: "muted" }, "Every line, pause and reaction has the time it needs. Whether it plays well is yours to see.") : null,
    ]);
  }

  // ------------------------------------------------------------------- the lanes
  function draw() {
    if (R.drag || !R.D) return;
    const D = R.D;
    const z = zoom();
    const width = Math.max(D.length_s, 1) * z;
    const box = (a, b) => ({ left: `${a * z}px`, width: `${Math.max(4, (b - a) * z)}px` });
    const row = (label, cls, kids) => h("div", { class: `tl-row ${cls}` }, h("div", { class: "tl-label" }, label), h("div", { class: "tl-track", style: { width: `${width}px` } }, kids));
    const every = [0.5, 1, 2, 5, 10, 30].find((x) => x * z >= 56) || 60;
    const ruler = row("Seconds", "tl-ruler", Array.from({ length: Math.floor(D.length_s / every) + 1 }, (_, i) => h("span", { class: "tl-tick", style: { left: `${i * every * z}px` } }, h("span", { class: "tl-tick-label" }, `${i * every}`))));
    ruler.lastChild.addEventListener("pointerdown", (e) => scrub(e, ruler.lastChild));
    const held = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    body.replaceChildren(ruler,
      row("Shots", "tl-shots", D.shots.map((s) => h("div", { class: "tl-block tl-shot rh-shot", dataset: { id: s.id }, style: box(s.start_s, s.end_s), title: titleOf(`shot:${s.id}`), on: { click: () => seek(s.start_s) } },
        (s.end_s - s.start_s) * z > 110 && s.picture && s.picture.kind === "image" ? h("img", { class: "tl-shot-thumb", src: s.picture.url, alt: "" }) : null,
        h("span", { class: "tl-shot-text" }, h("span", { class: "truncate" }, shortTitle(`shot:${s.id}`)), h("span", { class: "faint truncate rh-len" }, secs(s.end_s - s.start_s) + (s.pause ? ", with a pause" : ""))),
        endGrip(s)))),
      row("Lines", "rh-lines", D.lines.length ? D.lines.map((ln, i) => lineBlock(ln, i, box)) : h("span", { class: "tl-lane-empty" }, "Nobody speaks in this scene")));
    if (held) { const again = [...body.querySelectorAll("[data-key]")].find((x) => x.dataset.key === held); if (again) again.focus({ preventScroll: true }); }
    for (const b of body.querySelectorAll(".tl-shot")) { const s = shotAt(time()); b.classList.toggle("selected", !!s && b.dataset.id === s.id); }
  }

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

  /** Something moved by the arrow keys: shown at once, saved when the keys rest. */
  function keysOn(node, step) {
    let by = 0;
    let timer = 0;
    const save = () => { clearTimeout(timer); timer = 0; const n = by; by = 0; if (n) step(n, true); };
    node.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: -0.1, ArrowRight: 0.1 }[e.key];
      if (!d || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      e.stopPropagation();
      by = tenth(by + d * (e.shiftKey ? 5 : 1));
      step(by, false);
      clearTimeout(timer);
      timer = setTimeout(save, KEYS_MS);
    });
    node.addEventListener("blur", save);
  }

  function endGrip(s) {
    const was = s.end_s - s.start_s;
    const g = h("div", { class: "tl-grip to rh-grip", title: "Drag it to make this shot longer or shorter", dataset: { key: `end:${s.id}` },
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
    const save = (len) => (Math.abs(len - was) < 0.005 ? draw() : write({ op: "shot.set", scene: R.sid, id: s.id, length: len }, `${titleOf(`shot:${s.id}`)} lasts ${secs(len)} now. What comes after it moved along.`));
    g.addEventListener("click", (e) => e.stopPropagation());
    g.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || R.drag) return;
      e.preventDefault();
      e.stopPropagation();
      g.focus({ preventScroll: true });
      if (R.playing) pause();
      const z = zoom();
      let len = was;
      drag(e, g, (ev) => { len = Math.max(LEAST_S, ev.altKey ? Math.round((was + (ev.clientX - e.clientX) / z) * 100) / 100 : tenth(was + (ev.clientX - e.clientX) / z)); show(len); }, (kept) => (kept ? save(len) : draw()));
    });
    keysOn(g, (by, done) => { const len = Math.max(LEAST_S, tenth(was + by)); if (done) save(len); else show(len); });
    return g;
  }

  function lineBlock(ln, i, box) {
    const can = !!(ln.id || ln.who);
    const b = h("div", { class: `tl-block rh-line${ln.placed ? "" : " guess"}`, style: box(ln.at_s, ln.at_s + lasts(ln)), dataset: { key: `line:${i}` },
      title: `${ln.who || "Somebody"}: ${ln.text}\n${ln.placed ? `At ${fmt.tc(ln.at_s)}` : "Its time is not set: this is a guess"}. ${can ? "Drag it to move it." : "Add it as a line on Script, with who says it, to move it."}`,
      attrs: { tabindex: "0", role: "button", "aria-label": `${ln.who || "Somebody"}: ${ln.text}, at ${secs(ln.at_s)}` } }, h("span", { class: "truncate" }, ln.who ? h("b", {}, `${ln.who} `) : null, ln.text));
    if (!can) return b;
    const save = (at) => {
      if (Math.abs(at - ln.at_s) < 0.005) return void draw();
      write(ln.id ? { op: "line.set", scene: R.sid, id: ln.id, at } : { op: "line.add", scene: R.sid, who: ln.who, text: ln.text, at }, `It is said at ${fmt.tc(at)} now.`);
    };
    b.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || R.drag) return;
      e.preventDefault();
      b.focus({ preventScroll: true });
      if (R.playing) pause();
      const z = zoom();
      let at = ln.at_s;
      drag(e, b, (ev) => { if (Math.abs(ev.clientX - e.clientX) < 3 && at === ln.at_s) return; at = clamp(tenth(ln.at_s + (ev.clientX - e.clientX) / z), 0, length()); b.style.left = `${at * z}px`; }, (kept) => { if (kept && at !== ln.at_s) save(at); else { draw(); if (kept) seek(ln.at_s); } });
    });
    keysOn(b, (by, done) => { const at = clamp(tenth(ln.at_s + by), 0, length()); if (done) save(at); else b.style.left = `${at * zoom()}px`; });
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
    const text = await promptDialog({ title: "Write a note", label: `${titleOf(`shot:${s.id}`)}, ${secs(tenth(t - s.start_s))} in`, multiline: true, required: true, confirmLabel: "Add note" });
    if (typeof text !== "string") return;
    if (await attempt(() => api.note(project, { scope: s.id, text: `At ${secs(tenth(t - s.start_s))} into it: ${text}` }), "Note added. It stands on the shot.")) await host.ctx().refreshAll().catch(() => {});
  }

  function tell() {
    if (R.playing) pause();
    const s = shotAt(R.t);
    if (s) host.ctx().discuss(`shot:${s.id}`, titleOf(`shot:${s.id}`), { mode: "do", text: `Seen in the rehearsal${acting(s) ? ` (take ${s.played.n} of job ${s.played.job}, by H3)` : ""}, ${secs(tenth(R.t - s.start_s))} into this shot: ` });
  }

  function bar() {
    const D = R.D;
    const more = host.bar(D);
    setBar({
      state: `${D.shots.length} ${D.shots.length === 1 ? "shot" : "shots"}, ${secs(D.length_s)}`, what: "the rehearsal", main: more.main,
      others: [...arr(more.others), { label: act("ask", `Tell ${ai()} what you see`), onClick: tell }],
      more: [[act("note", "Write a note at this moment"), noteHere],
        D.reading.length ? [act("write_ai", `Have ${ai()} mend the timing`), () => host.ctx().discuss(`scene:${D.scene.id}`, titleOf(`scene:${D.scene.id}`), { mode: "do", send: true, text: `Mend the timing of scene ${D.scene.id}. The rehearsal says:\n${D.reading.map((x) => `- ${x.shot || x.line || "the scene"}: ${x.words}`).join("\n")}\nChange the lengths of its shots (fp shot set --length) and the times of its lines (fp line set --at) so that every line, pause and reaction has its time, and say in one line each what you changed and why. Keep the lengths I set by hand, the order, the words and the prompts as they are. Start nothing.` })] : null,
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
    const [w, x] = String(D.aspect || "16:9").split(/[:/x]/).map(Number);
    monitor.style.aspectRatio = w > 0 && x > 0 ? String(w / x) : "16 / 9";
    total.textContent = `of ${fmt.tc(D.length_s)}`;
    for (const ln of D.lines) {
      if (!ln.sound || !ln.sound.exists || R.sounds.has(ln.sound.url)) continue;
      const a = h("audio", { preload: "auto", src: ln.sound.url });
      a.addEventListener("loadedmetadata", () => { if (!R.dead) { draw(); paint(); } });
      R.sounds.set(ln.sound.url, a);
    }
    if (R.acted === null) R.acted = D.shots.some((x) => x.played && x.played.file && x.played.file.exists);
    if (R.t > D.length_s) seek(D.length_s);
    shown = null;
    drawFacts();
    draw();
    press();
    paint();
    bar();
  }

  function stop() {
    R.dead = true;
    R.playing = false;
    cancelAnimationFrame(R.raf);
    quiet();
    size.disconnect();
    document.removeEventListener("keydown", onKey);
    document.removeEventListener("keyup", onKeyUp);
  }

  return { el, update, stop };
}
