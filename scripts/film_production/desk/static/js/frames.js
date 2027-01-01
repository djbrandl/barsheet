// barsheet: the frames of the clip a take's shots came from, one dialog opened from the take's page. A frame gives the take its shot's framing and poses
// (scripts/film_production/frames.py). Pulling one attaches it at once; it is made on this PC at no cost.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, errorText, field, modal } from "./ui.js";
import { shortTitle } from "./names.js";
import { afterSave } from "./bar.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const round = (x) => Math.round(x * 1000) / 1000;
const listed = (x) => (x.length > 1 ? `${x.slice(0, -1).join(", ")} and ${x[x.length - 1]}` : x[0]);

/** openFrames(ctx, {job, read, onDone}). read(): the take as the page has it now, {job: with its `frames`, refs: what it sends, entry: a library entry by its id}.
    onDone: the page reads the world again. */
export function openFrames(ctx, { job, read, onDone }) {
  const typed = new Map(); // the moment typed for a shot
  const rows = h("div", {}), out = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;

  /** The shots' frames and which of them the take sends, as the page has them now. */
  const now = () => {
    const { job: at, refs, entry } = read();
    const shots = arr(at.frames && at.frames.shots);
    return { shots, entry, all: shots.flatMap((s) => s.frames), sent: new Set(refs.map((r) => r.ref)) };
  };

  /** What a press did, in one sentence for the bar: what is there that was not, and what is sent that was not. */
  function said(was) {
    const { shots, sent, entry } = now();
    const words = (ids) => {
      const each = shots.flatMap((s) => s.frames.filter((id) => ids.includes(id)).map((id) => `${shortTitle(`shot:${s.id}`)} at ${((entry(id) || {}).frame || {}).t} s`));
      return `the frame${each.length > 1 ? "s" : ""} of ${listed(each)}`;
    };
    const all = shots.flatMap((s) => s.frames);
    const pulled = all.filter((id) => !was.all.includes(id)), attached = all.filter((id) => sent.has(id) && !was.sent.has(id));
    if (!pulled.length) return attached.length ? `Attached: ${words(attached)}.` : "Nothing new to pull or attach.";
    if (String(pulled) === String(attached)) return `Pulled and attached: ${words(pulled)}.`;
    return `Pulled: ${words(pulled)}. ${attached.length ? `Attached: ${words(attached)}.` : "Not attached."}`;
  }

  async function press(body) {
    if (busy) return;
    busy = true;
    out.textContent = "";
    paint();
    const was = now();
    try {
      const res = await api.set(ctx.project, { scene: job.scene, id: job.id, ...body });
      if (onDone) await onDone();
      afterSave(ctx, res, said(was));
    } catch (e) {
      out.textContent = errorText(e);
    }
    busy = false;
    paint();
  }

  function row(s, { entry, sent }) {
    const middle = s.from === null ? "" : String(round((s.from + s.to) / 2));
    const at = h("input", { class: "input", type: "number", step: "any", min: s.from === null ? "0" : String(s.from), max: s.to === null ? "" : String(s.to),
      value: typed.has(s.id) ? typed.get(s.id) : middle, dataset: { kept: "", key: `at:${s.id}` }, attrs: { "aria-label": `At, in seconds, of ${shortTitle(`shot:${s.id}`)}` }, on: { input: () => typed.set(s.id, at.value) } });
    return h("div", { class: "fr-shot" },
      h("div", { class: "fm-sub" }, shortTitle(`shot:${s.id}`), s.from === null ? "" : `, ${s.from} to ${s.to} s`),
      s.frames.length ? h("div", { class: "sent" }, s.frames.map((id) => {
        const e = entry(id) || {};
        const words = `At ${(e.frame || {}).t} s of the clip, ${sent.has(id) ? "sent" : "not sent"}`;
        return h("figure", {}, e.file && e.file.url ? h("img", { src: e.file.url, alt: words, loading: "lazy" }) : null, h("figcaption", {}, words));
      })) : h("p", { class: "small muted" }, "No frame yet."),
      h("div", { class: "fc-row" }, field("At (s)", at),
        button(act("pull_frame"), { small: true, disabled: busy, onClick: () => press({ op: "job.frame", shot: s.id, ...(at.value.trim() === "" ? {} : { at: Number(at.value) }) }) })));
  }

  function paint() {
    const it = now();
    add(clear(rows), it.shots.map((s) => row(s, it)),
      it.shots.some((s) => !s.frames.length) ? button(act("pull_frames"), { small: true, kind: "primary", disabled: busy, onClick: () => press({ op: "job.frames" }) }) : null);
  }

  paint();
  modal({ title: act("frames_from_clip").words, wide: true, body: [rows, out], actions: [{ label: act("cancel", "Close"), kind: "ghost" }] });
}
