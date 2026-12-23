// barsheet: review on arrival (E36). With a film's switch on, each take and picture the director adds to it goes to Gemini
// by itself (desk/arrival_runs.py sends them). Here: the words of the switch in the film's settings, and what the film's
// page says about it: what waits, what goes (and Stop), what was sent and when, what was not read, and Go on after a stop.

import { api } from "./api.js";
import { h, add, clear, button, errorText, fmt } from "./ui.js";
import { itemLabel, itemHref } from "./form.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 4000;
const SENT_SHOWN = 3; // the last ones; the rest on opening
/** On a press that ends in a take, and on a take with no report yet. */
export const GOES_ON = "Review on arrival is on for this film";
export const goesOn = (sends) => (sends && sends.arrival ? `${GOES_ON}: the take it makes is then uploaded to Google for Gemini's facts, without another press.` : "");

/** The switch, as a field of the film's settings: what is sent is said before it is on. retelling: how many of the film's
    texts were written after the world's session notes, by Claude or by nobody can tell whom; null: the world has none. */
export const arrivalsField = (retelling) => ({
  key: "review_arrivals", label: "Review on arrival", kind: "bool",
  boxText: "Upload each take and picture I add to this film to Google, for Gemini's facts",
  hint: "On, every take and picture you add here from then on is uploaded without asking again, a take with its cast sheets, place plates, shot list and prompt. "
    + "What Claude adds, what is here already, and what you rule or replace before its turn is not sent. Turning it off drops what waits."
    + (retelling == null ? "" : ` Texts written after your session notes go along with a take or a picture that uses them, and may retell the notes: ${retelling} of this film's ${retelling === 1 ? "is" : "are"} such now.`),
});

/** What the desk says of one film, in sentences: st is GET run's review.arrivals (null: the desk has not looked yet). */
export function arrivalWords(st, fid) {
  const mine = st && st.films && st.films[fid];
  if (!mine) return { state: "The desk looks for new ones every few seconds.", left: [], sent: [], stopped: null, going: false };
  const n = arr(mine.waiting).length;
  const waits = n ? `${n} ${n === 1 ? "waits" : "wait"}` : "";
  const state = st.stopped ? `Stopped${waits ? `; ${waits}` : ""}. ${st.stopped}`
    : st.tool === false ? `The Gemini tool is not on this PC, so nothing is sent${waits ? `; ${waits}` : ""}.`
      : st.held && !mine.going ? `Nothing is sent now${waits ? `; ${waits}` : ""}. ${st.held}.`
        : mine.going ? { key: mine.going, waits }
          : waits ? `${waits} for a review.` : "Nothing waits for a review.";
  return { state, left: arr(mine.left).filter((x) => !arr(mine.sent).some((s) => s.key === x.key && s.said === x.said)), sent: arr(mine.sent), stopped: st.stopped || null, going: !!mine.going };
}

/** What the switch sent, newest first: [{key, words}]. */
export const sentWords = (sent, model) => arr(sent).map((x) => ({
  key: x.key, words: `${itemLabel(x.key, model) || x.key}, ${fmt.datetime(x.at) || x.at}${x.what ? `, ${x.what}` : ""}${x.said ? `: ${x.said}` : ""}` }));

function sentList(ctx, sent, model, open) {
  const rows = sentWords(sent, model).map((x) => h("li", {}, h("a", { href: itemHref(ctx.project, x.key, model, ctx.film) || undefined }, x.words)));
  if (!rows.length) return null;
  const rest = rows.slice(SENT_SHOWN);
  return h("div", { class: "small" }, h("div", {}, `Sent to Google by this switch (${rows.length}), the last first:`),
    h("ul", {}, rows.slice(0, SENT_SHOWN)),
    rest.length ? h("details", { class: "rn-tool", open: open || undefined }, h("summary", {}, `${rest.length} earlier`), h("ul", {}, rest)) : null);
}

/** The film page's words on it. since: the date the switch went on, or null; model: names items by their words. */
export function arrivalsLine(ctx, fid, since, model) {
  const el = h("div", { class: "fl-arrivals" });
  let sig = "";
  const paint = (st, problem) => {
    const w = arrivalWords(st, fid);
    const now = JSON.stringify([w, problem]);
    if (now === sig) return;
    sig = now;
    const sent = sentList(ctx, w.sent, model, !!el.querySelector("details[open]"));
    if (!since) {
      add(clear(el), h("div", {}, "off"), sent);
      return;
    }
    add(clear(el),
      h("div", {}, `on since ${fmt.datetime(since) || since}: each take and picture you add goes to Gemini`),
      h("div", { class: `small ${w.stopped ? "amber" : "muted"}` }, typeof w.state === "string" ? w.state : `Gemini is reading ${itemLabel(w.state.key, model) || w.state.key}${w.state.waits ? `; ${w.state.waits}` : ""}.`),
      w.going ? h("div", { class: "row" }, button("Stop", { small: true, title: "End the review that is going; what waits after it waits for Go on", onClick: () => press(api.reviewStop) })) : null,
      w.stopped ? h("div", { class: "row" }, button("Go on", { small: true, title: "Send what waits, one at a time", onClick: () => press(api.reviewGoOn) }), h("span", { class: "small muted" }, "The stop holds for every film of this world, and so does Go on.")) : null,
      sent,
      w.left.length ? h("ul", { class: "small amber" }, w.left.map((x) => h("li", {}, `${itemLabel(x.key, model) || x.key} was not read: ${x.said}`))) : null,
      problem ? h("div", { class: "small red" }, problem) : null);
  };
  async function press(what) {
    let problem = null;
    try { await what(ctx.project); } catch (e) { problem = errorText(e); }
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
    if (since) setTimeout(tick, LOOK_MS); // off: only what was sent before, which does not change
  };
  paint(null, null);
  setTimeout(tick, 50); // once the row is on the page
  return el;
}
