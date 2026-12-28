// barsheet: the trimmer of the Cut page. One shot over the whole of its take's file: which part of the picture plays, and from
// where to where its own sound is heard. The two ends of each are dragged, or moved a frame at a time with the arrow keys; the
// picture shows the frame under the pointer meanwhile. One drop, or one run of key presses, is one save.
//
// Every time here is in seconds of the take's file. A trim is {in, out, lead, tail}: the sound starts `lead` before the picture
// and goes on `tail` after it (minus: it starts later, ends sooner), so both move with the picture.

import { h, add, clear, button } from "./ui.js";
import { act, sign, face } from "./icons.js";
import { shortTitle } from "./names.js";

export const LEAST_S = 0.1; // a shot plays at least this long
const KEYS_MS = 700; // key presses closer than this are one change
const clamp = (x, lo, hi) => Math.min(Math.max(x, lo), hi);
const tidy = (x) => Math.round(x * 1000) / 1000;
const round = (x) => Math.round(x * 100) / 100;

const HANDLES = {
  in: ["picture", "Where the picture starts"], out: ["picture", "Where the picture ends"],
  lead: ["sound", "Where its sound starts"], tail: ["sound", "Where its sound ends"],
};

/** Where a handle stands in the file. */
export const spot = (v, k) => (k === "in" ? v.in : k === "out" ? v.out : k === "lead" ? v.in - v.lead : v.out + v.tail);

/** A trim with one handle put at a second of the file, kept inside the file and in order. */
export function moved(v, k, at, len) {
  if (k === "in") {
    const start = clamp(at, 0, v.out - LEAST_S);
    return { ...v, in: tidy(start), lead: tidy(Math.min(v.lead, start)) };
  }
  if (k === "out") return { ...v, out: tidy(clamp(at, v.in + LEAST_S, len)), tail: v.tail };
  const [a, b] = [v.in - v.lead, v.out + v.tail];
  return k === "lead" ? { ...v, lead: tidy(v.in - clamp(at, 0, b - LEAST_S)) } : { ...v, tail: tidy(clamp(at, a + LEAST_S, len) - v.out) };
}

/** The same stretch of time, taken from another place of the file. */
export function slid(v, by, len) {
  const d = clamp(by, -v.in, Math.max(-v.in, len - v.out));
  return { ...v, in: tidy(v.in + d), out: tidy(v.out + d), lead: tidy(Math.min(v.lead, v.in + d)) };
}

const same = (a, b) => ["in", "out", "lead", "tail"].every((k) => Math.abs(a[k] - b[k]) < 5e-4);

/**
 * opts: {show(at | null): the frame of the file to look at, save(value, handle): one save, whole(): as planned again,
 * playIt(): watch it from just before, wave(px): the file's sound drawn over px pixels, or null}.
 * draw({shot, trim, len, fps, planned}) shows a shot (null: none); cursor(at) puts the line where the picture is.
 */
export function trimmer(opts) {
  const el = h("div", { class: "tl-trim", hidden: true });
  let now = null; // what is drawn
  let v = null; // the trim as it stands under the hand
  let at = null; // the frame looked at
  let held = false;
  let timer = 0;
  let last = null;
  const parts = {};
  const pos = (s) => `${clamp((s / now.len) * 100, 0, 100)}%`;
  const snap = (s) => Math.round(s * now.fps) / now.fps;
  const said = () => {
    const runs = v.out - v.in;
    const off = runs - now.planned;
    return `Plays ${round(runs)} s${Math.abs(off) < 0.02 ? ", as planned" : `, ${round(Math.abs(off))} s ${off > 0 ? "longer" : "shorter"} than planned`}`;
  };

  function paint() {
    if (!now) return;
    for (const [name, a, b] of [["picture", v.in, v.out], ["sound", v.in - v.lead, v.out + v.tail]]) {
      parts[name].style.left = pos(a);
      parts[name].style.width = `${clamp(((clamp(b, 0, now.len) - a) / now.len) * 100, 0, 100)}%`;
    }
    for (const k of Object.keys(HANDLES)) {
      const s = clamp(spot(v, k), 0, now.len);
      parts[k].style.left = pos(s);
      parts[k].setAttribute("aria-valuenow", String(tidy(s)));
      parts[k].setAttribute("aria-valuetext", `${tidy(s)} seconds into the version`);
    }
    parts.says.textContent = said();
    cursor(at);
  }

  function cursor(s) {
    at = s;
    if (!now || !parts.line) return;
    parts.line.hidden = s === null || s < 0 || s > now.len;
    if (!parts.line.hidden) parts.line.style.left = pos(s);
    const here = s !== null && s >= 0 && s <= now.len;
    parts.from.disabled = !here || s > v.out - LEAST_S || Math.abs(s - v.in) < 5e-3;
    parts.to.disabled = !here || s < v.in + LEAST_S || Math.abs(s - v.out) < 5e-3;
  }

  function flush() {
    clearTimeout(timer);
    timer = 0;
    if (!now || same(v, now.trim)) return null;
    const [value, k, on, was] = [{ ...v }, last, now, now.trim];
    now.trim = value; // what is saved is not saved again
    return Promise.resolve(opts.save(value, k, now.shot)).then((ok) => {
      if (ok !== false || now !== on || on.trim !== value) return;
      on.trim = was; // it was not saved: the trimmer shows what plays
      if (!held && !timer) { v = { ...was }; paint(); }
    });
  }

  /** The frame to look at while a handle moves: the last one that plays, at an end. */
  const look = (k) => clamp(spot(v, k) - (k === "out" || k === "tail" ? 1 / now.fps : 0), 0, now.len);

  function set(next, k) {
    v = next;
    last = k;
    at = k === "slide" ? v.in : look(k);
    paint();
    opts.show(at);
  }

  function hold(e, node, move) {
    if (e.button !== 0 || held) return;
    e.preventDefault();
    e.stopPropagation();
    flush();
    held = true;
    const box = parts.pictures.getBoundingClientRect();
    const secs = (ev) => ((ev.clientX - box.left) / box.width) * now.len;
    const from = secs(e);
    const was = { ...v };
    let far = false;
    try { node.setPointerCapture(e.pointerId); } catch { /* the drag then ends where the pointer leaves */ }
    const go = (ev) => {
      if (ev.pointerId !== e.pointerId || (!far && Math.abs(ev.clientX - e.clientX) < 3)) return;
      far = true;
      move(secs(ev), from, was);
    };
    const end = (keep) => (ev) => {
      if (ev && ev.pointerId !== undefined && ev.pointerId !== e.pointerId) return;
      for (const [name, f] of Object.entries(on)) node.removeEventListener(name, f);
      document.removeEventListener("keydown", stop, true);
      held = false;
      if (!keep) { v = was; paint(); opts.show(null); } else if (far) flush(); else if (node === parts.picture) looked(from);
      if (now.next) draw(now.next);
    };
    const stop = (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); end(false)(); } };
    const on = { pointermove: go, pointerup: end(true), pointercancel: end(false), lostpointercapture: end(true) };
    for (const [name, f] of Object.entries(on)) node.addEventListener(name, f);
    document.addEventListener("keydown", stop, true);
  }

  function looked(s) {
    cursor(clamp(snap(s), 0, now.len));
    opts.show(at);
  }

  function handle(k) {
    const node = h("div", { class: `tl-grip ${k === "in" || k === "lead" ? "from" : "to"}`, dataset: { grip: k }, title: `${HANDLES[k][1]}: drag it, or use the arrow keys`,
      attrs: { role: "slider", tabindex: "0", "aria-label": HANDLES[k][1], "aria-valuemin": "0", "aria-valuemax": String(tidy(now.len)) } });
    node.addEventListener("pointerdown", (e) => { node.focus({ preventScroll: true }); hold(e, node, (s) => set(moved(v, k, snap(s), now.len), k)); });
    node.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault();
      e.stopPropagation();
      set(moved(v, k, snap(spot(v, k)) + (step * (e.shiftKey ? 10 : 1)) / now.fps, now.len), k);
      clearTimeout(timer);
      timer = setTimeout(flush, KEYS_MS);
    });
    node.addEventListener("blur", () => { if (timer) flush(); });
    return node;
  }

  function draw(next) {
    if (held) { now.next = next; return; } // under the hand: drawn when it lets go
    if (now && (!next || next.shot !== now.shot || next.trim.url !== now.url) && timer) flush();
    if (next && timer && next.shot === now.shot) return; // key presses not saved yet stand
    el.hidden = !next;
    if (!next) { now = v = at = null; clear(el); return; }
    now = { ...next, url: next.trim.url, next: null, trim: { in: next.trim.in, out: Math.min(next.trim.out, next.len), lead: next.trim.lead, tail: next.trim.tail } };
    v = { ...now.trim };
    const line = (cls, ...kids) => h("div", { class: `tl-trimtrack ${cls}` }, kids);
    parts.picture = h("div", { class: "tl-kept", title: "Drag it to play another part of the version, as long as this one" });
    parts.picture.addEventListener("pointerdown", (e) => hold(e, parts.picture, (s, from, was) => set(slid(was, snap(s - from), now.len), "slide")));
    parts.sound = h("div", { class: "tl-kept sound" });
    parts.line = h("div", { class: "tl-trimline", attrs: { "aria-hidden": "true" } });
    parts.says = h("span", { class: "tl-trimsays", attrs: { "aria-live": "polite" } });
    parts.from = button(act("start_here"), { small: true, title: "The shot starts at the frame you see (I)", onClick: () => here("in") });
    parts.to = button(act("end_here"), { small: true, title: "The shot ends with the frame you see (O)", onClick: () => here("out") });
    parts.pictures = line("pictures", next.trim.others.map((o) => h("div", { class: "tl-other", title: `${shortTitle(`shot:${o.shot}`)} plays this part`, style: { left: pos(o.in), width: `${((o.out - o.in) / now.len) * 100}%` } }, h("span", { class: "truncate" }, shortTitle(`shot:${o.shot}`)))), parts.picture, (parts.in = handle("in")), (parts.out = handle("out")));
    const wave = h("div", { class: "tl-trimwave" });
    parts.sounds = line("sounds", wave, parts.sound, (parts.lead = handle("lead")), (parts.tail = handle("tail")));
    for (const t of [parts.pictures, parts.sounds]) t.addEventListener("pointerdown", (e) => { if (e.button === 0 && !e.target.closest(".tl-grip, .tl-kept")) looked(((e.clientX - t.getBoundingClientRect().left) / t.getBoundingClientRect().width) * now.len); });
    parts.sound.addEventListener("pointerdown", (e) => looked(((e.clientX - parts.sounds.getBoundingClientRect().left) / parts.sounds.getBoundingClientRect().width) * now.len));
    add(clear(el),
      h("div", { class: "row wrap tl-trimhead" }, h("b", {}, "Trim"), parts.says,
        parts.from, parts.to, button(act("play", "Play it"), { small: true, title: "From just before it to just after it", onClick: () => { flush(); opts.playIt(); } }),
        next.trim.set ? button(act("put_back", "Put back as planned"), { small: true, kind: "ghost", onClick: () => { clearTimeout(timer); timer = 0; opts.whole(); } }) : null),
      h("div", { class: "tl-trimgrid" },
        h("span", {}, face(sign("take", "Picture"))), h("div", { class: "tl-trimbox" }, parts.pictures),
        h("span", {}, face(sign("speaker", "Its sound"))), h("div", { class: "tl-trimbox" }, parts.sounds), h("div", { class: "tl-trimlines", attrs: { "aria-hidden": "true" } }, parts.line)));
    paint();
    const shown = now;
    opts.wave(next.trim).then((c) => { if (c && now === shown) add(clear(wave), c); }).catch(() => {});
  }

  /** The end of the picture put at the frame that is seen; the last frame that plays is that one. */
  function here(k) {
    if (!now || at === null || (k === "in" ? parts.from : parts.to).disabled) return;
    set(moved(v, k, k === "in" ? at : Math.min(now.len, at + 1 / now.fps), now.len), k);
    flush();
  }

  return { el, draw, cursor: (s) => { if (!held && !timer) cursor(s); }, here, flush, busy: () => held || !!timer };
}
