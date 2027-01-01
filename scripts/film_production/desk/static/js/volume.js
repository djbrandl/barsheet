// barsheet: how loud something of the film is, as a slider that is heard while it is dragged and saved when it is let go (the Cut page, the Bar
// Sheet), and the one way an element of a page is made louder than its file is.

import { h, SLIDES } from "./ui.js";

export const LOW = -40; // the slider's quiet end, in dB; a sound set lower in its form keeps that and stands at this end
export const HIGH = 12;
const KEYS_MS = 500; // the arrow keys move it a step at a time: it is saved once they rest
const PRESS_MS = 250; // a press may be the first of two
export const inDb = (x) => `${x > 0 ? "+" : ""}${Math.round(x * 10) / 10} dB`;

/**
 * of: what it is the volume of; value: in dB; mute: whether it is silent now; hear(dB): while it is dragged; save(dB): once it is let go, the
 * answer whether it was saved. off: why it cannot be moved. mixed: it stands for several that are not alike, so any value of it is a new one.
 * A double press takes it back to 0 dB, as the file is.
 */
export function volume({ key, of, value, mute = false, off = "", mixed = false, hear = null, save }) {
  let saved = null; // where the slider stands for what is saved: a value between its steps, or under its end, stays until it is moved
  let timer = 0;
  let byKey = false;
  let any = mixed;
  const said = h("span", { class: "vol-db mono" }, mute ? "muted" : inDb(value));
  const show = (x) => { said.textContent = inDb(x); slide.setAttribute("aria-valuetext", inDb(x)); if (hear) hear(x); };
  const settle = async () => {
    clearTimeout(timer);
    const x = Number(slide.value);
    if (x === saved && !any) return;
    any = false;
    const was = saved;
    saved = x;
    if (await save(x) === false) { saved = was; slide.value = String(was); show(was === drawn ? value : was); }
  };
  const slide = h("input", { type: "range", min: String(LOW), max: String(HIGH), step: "0.5", disabled: Boolean(off), dataset: { key: `vol:${key}` },
    title: off || `The volume of ${of}: drag it, or use the arrow keys. 0 dB is as loud as its file; a double press goes back there.`, attrs: { "aria-label": `The volume of ${of}`, "aria-valuetext": inDb(value) },
    on: {
      input: () => show(Number(slide.value)),
      change: () => { clearTimeout(timer); timer = setTimeout(settle, byKey ? KEYS_MS : PRESS_MS); },
      pointerdown: () => { byKey = false; },
      keydown: (e) => { if (SLIDES.includes(e.key)) { byKey = true; e.stopPropagation(); } }, // its arrows are its own, not the page's
      dblclick: () => { slide.value = "0"; show(0); settle(); },
    } });
  slide.value = String(value);
  const drawn = saved = Number(slide.value);
  return h("span", { class: `vol${mute ? " off" : ""}` }, slide, said);
}

const wired = new WeakMap();
let actx = null;

/** An element of the page at so many dB. One louder than its file goes through the page's own sound, which an element alone cannot do. */
export function setLoud(el, db, mute = false) {
  const x = mute ? 0 : 10 ** ((db || 0) / 20);
  let gain = wired.get(el);
  if (!gain && x > 1) {
    try {
      actx = actx || new AudioContext();
      const node = actx.createMediaElementSource(el);
      gain = actx.createGain();
      node.connect(gain).connect(actx.destination);
      wired.set(el, gain);
    } catch {
      gain = null; // it plays as loud as its file is
    }
  }
  if (gain) { el.volume = 1; gain.gain.value = x; } else el.volume = Math.min(1, x);
}

/** Inside a press: a page's own sound starts only there. */
export function wakeSound() {
  if (actx && actx.state === "suspended") actx.resume().catch(() => {});
}
