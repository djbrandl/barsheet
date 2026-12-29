// barsheet: a notice from this PC when something needs the director, or is done, while the desk is not on screen: Claude asks,
// Claude is done, a run has ended. Off until it is turned on in Settings; the browser asks once whether it may.

import { ai } from "./models.js";

const KEY = "barsheet.notices";
const can = () => typeof Notification === "function";

export const noticesOn = () => {
  try {
    return can() && Notification.permission === "granted" && localStorage.getItem(KEY) === "1";
  } catch {
    return false; // no storage: it was never turned on
  }
};

/** Turn them on or off. -> what to say: on, off, or why not. */
export async function setNotices(on) {
  if (!can()) return "This browser shows no notices.";
  if (on && (await Notification.requestPermission()) !== "granted") return "The browser does not allow notices from the desk. Allow them beside its address, then turn them on here.";
  localStorage.setItem(KEY, on ? "1" : "0");
  return on ? `You get a notice when ${ai()} asks or is done, and when a take, a review or a recording ends, while the desk is not on screen.` : "No more notices.";
}

/** Say it, unless the desk is in front of the director. A press on it brings the desk back, at `to`. */
export function notice(title, body, to) {
  if (!noticesOn() || (!document.hidden && document.hasFocus())) return;
  const n = new Notification(title, { body: String(body || "").slice(0, 200), tag: `barsheet:${title}` });
  n.onclick = () => {
    window.focus();
    if (to) location.hash = to;
    n.close();
  };
}
