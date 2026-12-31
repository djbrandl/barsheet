// barsheet: the panel of one Gemini review: of an item, of a whole cut, of a clip as a story, or of a picture put into words.
// It opens with the list of what would go to Google already made (the tool's dry run: nothing is sent, nothing is written)
// and one button that sends exactly that. A list that no longer holds is made again and shown again; the press is always on
// a list that was seen. Then the running state with Stop, how it ended, and the way to the report.

import { act, face } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, errorText, fmt } from "./ui.js";
import { itemHref, itemLabel } from "./form.js";
import { stepHref } from "./nav.js";
import { endLook, quoteFacts, listOr, timeRow } from "./runs.js";

const POLL_MS = 2000;
const arr = (x) => (Array.isArray(x) ? x : []);
export const MOVED = "What would be sent changed since it was listed, so nothing was sent. This is the list as it is now.";
export const OLD = "The list had stood for a while, so it was made again. Nothing was sent.";

/** What the press gets, in one line. label: the item as the page calls it. */
export function asks(q, label) {
  if (q.cut) return "Gemini watches the whole cut with its sound and says when each shot is on screen";
  if (q.brief_kind === "arc") return "Gemini reads the clip as a story: what happens in order, the turn, the shots, the ending";
  if (q.brief_kind === "layout") return "Gemini reads the clip as a rough 3D set: where things stand, where people go, where the camera is";
  if (q.brief_kind === "shots") return "Gemini reads the video as a film: its scenes, and in each shot what happens, who is seen and how it is framed";
  if (q.brief_kind === "describe") return `Gemini puts ${label} into words`;
  if (q.brief_kind === "style") return `Gemini puts the art style of ${label} into words, and leaves out what it shows`;
  return `Gemini looks at ${label} and lists facts, no judgment`;
}

/** What is kept of the answer, and where the director finds it. */
export function comesBack(q) {
  if (q.cut) return "A report on the Cut page, with each shot's time as Gemini saw it";
  if (["describe", "style"].includes(q.brief_kind)) return "Words to read here first; nothing is saved until you use them";
  if (q.brief_kind === "arc") return "A report on the clip, which the idea is written from";
  if (q.brief_kind === "layout") return "A set and its cameras, to look over here first; the scene stays as it is until you lay it out";
  if (q.brief_kind === "shots") return "The list below filled in, for you to correct; the film stays as it is until you create them";
  return /^(?:take|rung|shot):/.test(String(q.key)) ? "A report with the item, and each fact it lists on its shot" : "A report with the item";
}

/** The list, as rows [label, value]. */
export function sendRows(q, label) {
  const files = arr(q.files);
  const what = q.cut
    ? [h("div", {}, `The cut, ${q.cut.length} long, as one file (${q.total_size}). It is made on this PC from these and deleted after:`),
      listOr(files.map((f) => `${f.says}: ${f.name}`), "")]
    : [listOr(files.map((f) => `${f.shows ? `${f.shows}${["layout", "shots"].includes(q.brief_kind) ? "" : ", to compare with"}: ` : ""}${f.name}, ${f.size}${f.proxy ? ", as a smaller copy" : ""}`), "No file"),
      files.length > 1 ? h("div", { class: "small muted" }, `${files.length} files, ${q.total_size} in all`) : null];
  const own = arr(q.sent_too).length ? listOr(q.sent_too, "") : null;
  const words = q.cut ? "The shot list" : String(q.key).startsWith("take:") ? "The shot list and the prompt" : "";
  return [
    ["What happens", asks(q, label)],
    ["Goes to Google", [what, own, h("div", { class: "small" }, `${words ? `${words}, in the` : "The"} request below. Nothing else.`)]],
    arr(q.not_sent).length ? [q.cut ? "Not in it" : "Stays here", listOr(q.not_sent, "")] : null,
    ["What comes back", comesBack(q)],
    ["Cost", "None: it uses your Gemini plan"],
    timeRow(q.time),
  ];
}

/** An error of the desk: its sentence, and what stands in the way under it. */
const refused = (e) => h("div", { class: "rn-refused", attrs: { role: "alert" } },
  h("div", { class: "red" }, errorText(e)), arr(e && e.lines).length ? h("ul", { class: "rn-list" }, e.lines.map((x) => h("li", {}, x))) : null);

/** reviewPanel(ctx, {item: key, brief?, label?, file?}) -> {el, stop(), going()}. going: sent, and nothing says it failed. */
export function reviewPanel(ctx, it) {
  const { project } = ctx;
  const body = h("div", { class: "rn-body" });
  const el = h("div", { class: "rn" }, body);
  // look: reading what goes on; listing; ready; sending; running; ended; refused (no list); busy (another review goes)
  const S = { phase: "look", quote: null, run: null, earlier: null, error: null, notice: "", other: "", model: null, timer: 0, clock: null, over: false };
  const label = () => it.label || itemLabel(it.item, S.model);

  /** "02:31" since the run started. */
  const elapsed = () => {
    const t0 = S.run && S.run.started ? Date.parse(S.run.started) : NaN;
    if (Number.isNaN(t0)) return "";
    const s = Math.max(0, Math.floor((Date.now() - t0) / 1000));
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  };
  const beat = setInterval(() => { if (S.phase === "running" && S.clock) S.clock.textContent = elapsed(); }, 1000);

  function endView(r) {
    const film = it.item.startsWith("film:");
    const where = film ? stepHref(project, it.item.slice(5), "cut") : itemHref(project, it.item, S.model);
    const log = [r.said, r.report && `report: ${r.report}`, r.log && `log: ${r.log}`].filter(Boolean);
    return [
      h("div", { class: `rn-end ${endLook(r.state)}`, attrs: { role: "status" } }, r.outcome || r.state),
      r.state === "refused" && r.said ? h("p", { class: "small" }, r.said.replace(/^refused: ./, (m) => m.slice(-1).toUpperCase())) : null,
      r.state === "turned" && toolWords(r.said) ? h("p", { class: "small" }, `Its words for it: "${toolWords(r.said)}".`) : null,
      r.state === "done" && where ? h("div", {}, h("a", { class: "btn small", href: where }, face(act("open", "Go to the Report")))) : null,
      log.length ? h("details", { class: "rn-tool" }, h("summary", {}, "Details of the run"), h("pre", { class: "rn-lines" }, log.join("\n"))) : null,
    ];
  }

  function paint() {
    if (S.over) return;
    clear(body);
    if (S.other) add(body, h("p", { class: "small warn" }, S.other));
    if (S.notice) add(body, h("p", { class: "small warn", attrs: { role: "status" } }, S.notice));
    if (S.phase === "look" || S.phase === "listing") add(body, h("div", { class: "muted small" }, spinner(), " Listing what would go to Gemini. Nothing is sent yet."));
    if (S.phase === "running") {
      S.clock = h("span", { class: "mono" }, elapsed());
      add(body, h("div", { class: "rn-state", attrs: { role: "status" } }, spinner(), " Gemini is at it: ", S.clock),
        h("p", { class: "small muted" }, "You can close this; it goes on."),
        h("div", { class: "row" }, button(act("stop"), { small: true, title: "What Gemini has by then may have been uploaded", onClick: stopIt })));
    }
    if (S.phase === "ended" && S.run) add(body, endView(S.run));
    if (S.phase === "ready" || S.phase === "sending") {
      const q = S.quote;
      const go = button(act("send", "Send to Google"), { kind: "primary small", onClick: send });
      if (S.phase === "sending") go.setAttribute("aria-disabled", "true");
      add(body,
        S.earlier && !it.brief ? h("div", { class: "small muted" }, `The last one here${S.earlier.ended ? `, ${fmt.datetime(S.earlier.ended)}` : ""}: ${S.earlier.outcome || S.earlier.state}`) : null,
        quoteFacts(sendRows(q, label())),
        q.brief ? h("details", { class: "rn-tool" }, h("summary", {}, "The request, word for word"), h("pre", { class: "rn-lines" }, q.brief)) : null,
        h("div", { class: "row wrap" }, go, h("span", { class: "small muted" }, "Nothing is sent before this press.")));
    }
    if (S.error) add(body, refused(S.error));
    if (S.phase === "ended" || S.phase === "refused") add(body, h("div", { class: "row" }, button(act("refresh", S.phase === "ended" ? "Send It Again" : "Read Again"), { small: true, title: "Lists what would go first", onClick: () => { S.notice = ""; list(); } })));
  }

  /** Make the list. Nothing is sent. */
  async function list() {
    if (S.over || ["listing", "sending", "running"].includes(S.phase)) return;
    S.phase = "listing";
    S.error = null;
    paint();
    try {
      const q = await api.reviewPrepare(project, { key: it.item, brief: it.brief || "review", ...(it.file ? { file: it.file } : {}) });
      if (S.over) return void drop(q);
      S.quote = q;
      S.phase = "ready";
    } catch (e) {
      S.quote = null;
      S.error = e;
      S.phase = "refused";
    }
    paint(); // the button is not focused: a key pressed meanwhile must not send
  }

  async function send() {
    if (S.phase !== "ready" || !S.quote) return;
    S.phase = "sending";
    S.error = null;
    S.notice = "";
    paint();
    try {
      const res = await api.reviewStart(project, { quote: S.quote.quote });
      S.run = (res && res.run) || null;
      S.quote = null;
      S.phase = "running";
      paint();
      look();
    } catch (e) {
      S.phase = "refused";
      if (e && e.status === 410) { // the list had run out: it is made and shown again, and waits for its own press
        S.notice = OLD;
        return void list();
      }
      S.quote = null;
      S.error = e;
      paint();
    }
  }

  async function stopIt() {
    S.error = null;
    try { await api.reviewStop(project); } catch (e) { S.error = e; }
    await look();
  }

  /** What GET run says: this item's own run, or another one that has the place. */
  async function look() {
    clearTimeout(S.timer);
    if (S.over) return;
    let st;
    try {
      st = await api.run(project);
    } catch {
      S.timer = setTimeout(look, POLL_MS * 2);
      return;
    }
    if (S.over) return;
    const slot = (st && st.review) || {};
    const mine = slot.run && slot.run.key === it.item && (slot.run.brief || "review") === (it.brief || "review") ? slot.run : null;
    const was = S.phase;
    S.other = "";
    if (mine && mine.state === "running") {
      S.run = mine;
      S.phase = "running";
    } else if (was === "running") {
      S.run = mine || { state: "unknown", outcome: "How it ended is not known to this page. The item's reports say whether it left one." };
      S.phase = "ended";
      if (S.run.state === "refused" && /changed since it was shown/.test(S.run.said || "")) {
        S.notice = MOVED;
        return void list();
      }
    } else if (slot.busy && (was === "look" || was === "busy")) {
      S.phase = "busy";
      S.other = `Gemini is at ${itemLabel(slot.busy.key, S.model) || "another item"} now, one at a time. What would go is listed here when it is done.`;
    } else if (was === "look" || was === "busy") {
      S.earlier = mine;
      return void list();
    } else return;
    if (S.phase !== was || S.phase === "busy") paint();
    if (S.phase === "running" || S.phase === "busy") S.timer = setTimeout(look, POLL_MS);
  }

  /** A list nobody sends gives its place back, so that reviews on arrival go on. */
  const drop = (q) => { if (q) api.reviewCancel(project, { quote: q.quote }).catch(() => {}); };
  function stop() {
    if (S.over) return;
    S.over = true;
    clearTimeout(S.timer);
    clearInterval(beat);
    if (S.phase === "ready") drop(S.quote);
  }

  paint();
  (async () => {
    try { S.model = await api.model(project); } catch { S.model = null; }
    look();
  })();
  return { el, stop, going: () => ["running", "sending"].includes(S.phase) || (S.phase === "ended" && S.run.state === "done") };
}

/** The tool's own sentence in a run's last line: failed: ... ("..."); log ... */
export const toolWords = (said) => (/\("(.*)"\)/.exec(said || "") || [])[1] || "";
