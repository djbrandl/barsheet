// barsheet: a take that follows a clip, one dialog opened from the take's page. A video of the library, a stretch of it, and what the model is given of that:
// its depth, its skeleton, its motion or the clip itself. It is made on this PC at no cost and watched here; Attach gives it to the take, whose prompt then says what it is.

import { TRACKS } from "./schema.js";
import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, errorText, field, modal, spinner } from "./ui.js";
import { titleOf, nameOf } from "./names.js";
import { jobHref } from "./place.js";
import { stayer } from "./nav.js";
import { afterSave } from "./bar.js";
import { clipPick } from "./clippick.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 1000;
const WAIT_MS = 400;
const round = (x) => Math.round(x * 100) / 100;

/** What the models can be given of a clip: {as_long, tried}, by the model; no entry: it follows no video. */
export const follows = (model, target) => ((model && model.vocab && model.vocab.follows) || {})[target] || null;

/** openFollowClip(ctx, {job, model, onDone}). model: the world as the page has it (its cast and its library). */
export async function openFollowClip(ctx, { job, model, onDone }) {
  const { project } = ctx;
  const can = follows(model, job.target);
  const was = (job.follows && job.follows.track) || null;
  const lib = new Map(arr(model.library).map((e) => [e.id, e]));
  const shown = [...new Set(arr(job.refs || (job.sent && job.sent.refs)).flatMap((r) => arr((lib.get(r.ref) || {}).cast)))];
  const S = { it: null, error: "", asked: 0, saving: false, kind: (was && was.kind) || Object.keys(TRACKS)[0] };
  const pick = clipPick(ctx, { id: was && was.of, onPick: () => chosen() });
  const video = h("video", { class: "fc-video", controls: true, muted: true, playsInline: true, preload: "metadata", attrs: { "aria-label": "The clip" } });
  const num = (value, label) => h("input", { class: "input", type: "number", min: "0", step: "any", value: String(value), attrs: { "aria-label": label }, on: { input: later } });
  const from = num(was ? was.start : 0, "From"), long = num(was ? was.seconds : job.duration_s || 5, "Length");
  const caption = h("input", { class: "input", type: "text", placeholder: "8-16", attrs: { "aria-label": "A caption in the picture" }, on: { input: later } });
  const who = h("select", { class: "select", attrs: { "aria-label": "Whose motion it is" } }, h("option", { value: "" }, "Whoever the take shows there"),
    arr(model.cast).map((c) => h("option", { value: c.name }, c.name)));
  who.value = was ? (job.follows.who || "") : shown[0] || "";
  const captionRow = field("Caption burned into the clip", caption, "Where it stands, in percent from the top, so that it is left out. Empty: there is none.");
  const kinds = h("div", { class: "bo-takes" }), made = h("div", { class: "fc-made", attrs: { "aria-live": "polite" } }), says = h("div", { class: "small muted" }), stretch = h("div", { hidden: true });
  let timer = 0;

  const body = () => ({ clip: pick.id(), kind: S.kind, start: Number(from.value), seconds: Number(long.value), ...(["depth", "motion"].includes(S.kind) && caption.value.trim() ? { caption: caption.value.trim() } : {}) });
  const whole = () => Boolean(pick.id()) && from.value !== "" && Number(from.value) >= 0 && Number(long.value) > 0;
  function later() { clearTimeout(timer); S.asked += 1; S.it = null; S.error = ""; paint(); timer = setTimeout(look, WAIT_MS); }

  /** Why the model could not be given this length; "" when it can. */
  const wrong = () => {
    const n = Number(long.value);
    return n < can.least || n > can.most ? `${can.name} follows a video of ${can.least} to ${can.most} seconds.` : can.as_long && !Number.isInteger(n) ? `${can.name} makes a take as long as the video it follows, in whole seconds.` : "";
  };

  /** Another clip: one that was dropped here is not among those the dialog opened with. */
  async function chosen() {
    later();
    if (pick.id() && !lib.has(pick.id())) {
      try { for (const e of arr((await api.model(project)).library)) lib.set(e.id, e); } catch (e) { S.error = errorText(e); paint(); return; }
    }
    source();
  }

  /** The chosen clip in the player. */
  function source() {
    const e = lib.get(pick.id()) || {};
    const url = e.file && e.file.exists ? e.file.url : "";
    stretch.hidden = !pick.id();
    video.hidden = !url;
    if (video.getAttribute("src") !== url) { if (url) video.src = url; else video.removeAttribute("src"); }
  }

  /** How the chosen track stands. what: make or stop it. */
  async function look(what) {
    clearTimeout(timer);
    if (!whole()) { S.it = null; return paint(); }
    const n = ++S.asked;
    try {
      const it = await api.track(project, { ...body(), ...(typeof what === "string" ? { act: what } : {}) });
      if (n !== S.asked) return;
      S.it = it;
      S.error = "";
    } catch (e) {
      if (n !== S.asked) return;
      S.error = errorText(e);
    }
    if (!m.el.isConnected) return;
    paint();
    if (S.it && !S.error && (S.it.state === "making" || S.it.busy)) timer = setTimeout(look, LOOK_MS);
  }

  function paintKinds() {
    const why = (S.it && S.it.can) || {};
    const now = JSON.stringify([S.kind, why]);
    if (kinds.dataset.now === now) return;
    kinds.dataset.now = now;
    add(clear(kinds), Object.entries(TRACKS).map(([k, t]) => h("label", { class: "bo-take" },
      h("input", { type: "radio", name: "fc-kind", value: k, checked: k === S.kind, on: { change: () => { S.kind = k; later(); } } }), h("span", {}, t.label),
      h("span", { class: "small muted" }, why[k] || t.help))));
  }

  function paint() {
    const { it } = S;
    paintKinds();
    captionRow.hidden = !["depth", "motion"].includes(S.kind);
    const ready = Boolean(it && it.state === "ready" && it.file && !wrong());
    m.buttons[0].disabled = S.saving || !ready;
    m.buttons[0].title = ready ? "" : "Make it first, and watch it.";
    const n = round(Number(long.value));
    clear(says);
    if (!can.tried) add(says, h("p", {}, "No clip or track was tried with this model yet. HappyWan and MAGI-2 followed all four."));
    if (can.as_long && n > 0 && n !== job.duration_s) add(says, h("p", {}, `This model makes the take as long as the video it follows: the take becomes ${n} s long.`));
    if (job.guide && !job.follows && (arr(job.takes).length || (job.prompt && job.prompt.v))) add(says, h("p", {}, "This take keeps its blockout. A copy of it follows the clip."));
    const now = JSON.stringify([S.error, whole(), wrong(), S.kind, it && [it.state, it.share, it.why, it.busy, it.file && it.file.url, it.can[S.kind]]]);
    if (made.dataset.now === now) return;
    made.dataset.now = now;
    clear(made);
    if (S.error) return void add(made, h("p", { class: "hint red", attrs: { role: "alert" } }, S.error));
    if (!whole()) return void add(made, h("p", { class: "small muted" }, "Choose the clip and the stretch first."));
    if (wrong()) return void add(made, h("p", { class: "hint red" }, wrong()));
    if (!it) return void add(made, h("p", { class: "small muted" }, spinner()));
    if (ready) return void add(made, h("video", { class: "fc-video", src: it.file.url, controls: true, muted: true, loop: true, autoplay: true, playsInline: true, attrs: { "aria-label": TRACKS[S.kind].label } }));
    const stop = () => button(act("stop"), { small: true, kind: "ghost", onClick: () => look("stop") });
    if (it.state === "making") {
      return void add(made, h("div", { class: "row wrap" }, spinner(), h("span", { class: "small muted" }, it.share ? `Making it on this PC: ${Math.round(it.share * 100)}%` : "Making it on this PC..."), stop()));
    }
    if (it.busy) return void add(made, h("div", { class: "row wrap" }, spinner(), h("span", { class: "small muted" }, "Another one is being made now."), stop()));
    const why = it.can[S.kind];
    add(made, it.why ? h("p", { class: "hint red" }, it.why) : null, why ? h("p", { class: "hint red" }, why) : null,
      button(S.kind === "raw" ? act("make_track", "Cut This Stretch") : act("make_track"), { small: true, kind: "primary", disabled: Boolean(why), onClick: () => look("make") }),
      h("p", { class: "small muted" }, "On this PC, at no cost."));
  }

  async function save(close) {
    if (S.saving) return;
    S.saving = true;
    paint();
    const stayed = stayer();
    try {
      const res = await api.set(project, { op: "job.track", scene: job.scene, id: job.id, ...body(), ...(who.value ? { who: who.value } : {}) });
      const key = String((res.change && res.change.item) || `job:${job.id}`), id = key.slice(key.indexOf(":") + 1);
      close();
      afterSave(ctx, res, id === job.id ? "The take follows the clip now." : `This is the new take, which follows the clip: ${titleOf(key)}.`);
      if (id !== job.id) { await ctx.refreshProject(); if (stayed()) ctx.navigate(jobHref(ctx, { id })); } else if (onDone) await onDone();
    } catch (e) {
      S.error = errorText(e);
      S.saving = false;
      paint();
    }
  }

  add(stretch, video, h("div", { class: "fc-row" }, field("From, in seconds", from), field("Length, in seconds", long),
    button(act("use_times", "Start at This Picture"), { small: true, onClick: () => { from.value = String(round(video.currentTime)); later(); } })));
  const m = modal({ title: act("follow_clip").words, wide: true, onClose: () => { clearTimeout(timer); S.asked += 1; },
    body: [h("div", { class: "fm-sub" }, "1. The clip"), pick.els, stretch,
      h("div", { class: "fm-sub" }, "2. What the model is given of it"), kinds, captionRow, made,
      h("div", { class: "fm-sub" }, "3. Whose motion it is"), who, says],
    actions: [{ label: act("attach"), kind: "primary", onClick: save }, { label: act("cancel"), kind: "ghost" }] });
  paint();
  await pick.load();
  for (const e of arr((await api.model(project)).library)) lib.set(e.id, e);
  source();
  look();
}

/** What a take follows, in words: "Depth of <the clip>, 3 to 11 s". */
export function followsWords(f) {
  if (!f || !f.track) return "";
  const { kind, of, start, seconds } = f.track;
  return `${TRACKS[kind].label} of ${nameOf(`library:${of}`, of)}, ${round(start)} to ${round(start + seconds)} s${f.who ? `, as ${f.who}` : ""}`;
}
