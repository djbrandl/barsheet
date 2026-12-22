// barsheet: review on arrival (E36). With a film's switch on, each take and picture the director adds to it goes to Gemini
// by itself (desk/arrival_runs.py sends them). Here: the words of the switch in the film's settings, and what the film's
// page says about it: what waits, what goes, what was not read, and Go on after a stop.

import { api } from "./api.js";
import { h, add, clear, button, errorText } from "./ui.js";
import { itemLabel } from "./form.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 4000;

/** The switch, as a field of the film's settings: what is sent is said before it is on. */
export const ARRIVALS_FIELD = {
  key: "review_arrivals", label: "Review on arrival", kind: "bool",
  boxText: "Upload each take and picture I add to this film to Google, for Gemini's facts",
  hint: "Off unless you turn it on. On: from now on every take and picture you add here, a take from a run you start included, is uploaded without asking you again. "
    + "A take goes with the cast sheets and place plates of its shots, the shot list and its prompt; a picture goes with the words of its shots. "
    + "What Claude adds is not sent, nor what is here already.",
};

/** What the desk says of one film, in sentences: st is GET run's review.arrivals (null: the desk has not looked yet). */
export function arrivalWords(st, fid) {
  const mine = st && st.films && st.films[fid];
  if (!mine) return { state: "The desk looks for new ones every few seconds.", left: [], stopped: null };
  const n = arr(mine.waiting).length;
  const waits = n ? `${n} ${n === 1 ? "waits" : "wait"}` : "";
  const state = st.stopped ? `Stopped${waits ? `; ${waits}` : ""}. ${st.stopped}`
    : st.tool === false ? `The Gemini tool is not on this PC, so nothing is sent${waits ? `; ${waits}` : ""}.`
      : st.held && !mine.going ? `Nothing is sent now${waits ? `; ${waits}` : ""}. ${st.held}.`
        : mine.going ? { key: mine.going, waits }
          : waits ? `${waits} for a review.` : "Nothing waits for a review.";
  return { state, left: arr(mine.left), stopped: st.stopped || null };
}

/** The film page's words on it. since: the date the switch went on, or null; model: names items by their words. */
export function arrivalsLine(ctx, fid, since, model) {
  if (!since) return "off";
  const el = h("div", { class: "fl-arrivals" });
  let sig = "";
  const paint = (st, problem) => {
    const w = arrivalWords(st, fid);
    const now = JSON.stringify([w, problem]);
    if (now === sig) return;
    sig = now;
    add(clear(el),
      h("div", {}, "on: each take and picture you add goes to Gemini"),
      h("div", { class: `small ${w.stopped ? "amber" : "muted"}` }, typeof w.state === "string" ? w.state : `Gemini is reading ${itemLabel(w.state.key, model) || w.state.key}${w.state.waits ? `; ${w.state.waits}` : ""}.`),
      w.stopped ? h("div", { class: "row" }, button("Go on", { small: true, title: "Send what waits, one at a time", onClick: goOn })) : null,
      w.left.length ? h("ul", { class: "small amber" }, w.left.map((x) => h("li", {}, `${itemLabel(x.key, model) || x.key} was not read: ${x.said}`))) : null,
      problem ? h("div", { class: "small red" }, problem) : null);
  };
  async function goOn() {
    let problem = null;
    try { await api.reviewGoOn(ctx.project); } catch (e) { problem = errorText(e); }
    await look(problem);
  }
  async function look(problem = null) {
    let st;
    try { st = await api.run(ctx.project); } catch { return; }
    paint(st && st.review && st.review.arrivals, problem);
  }
  const tick = async () => {
    if (!el.isConnected) return; // the page is gone, and this row with it
    if (!document.hidden) await look();
    setTimeout(tick, LOOK_MS);
  };
  paint(null, null);
  setTimeout(tick, 50); // once the row is on the page
  return el;
}
