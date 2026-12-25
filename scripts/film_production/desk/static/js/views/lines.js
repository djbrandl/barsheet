// barsheet: a scene's spoken lines (on the Script step, one part per scene). Each line: speaker (cast or narrator),
// text, the voice it is spoken with (its own override marked, else the speaker's), time, note, and the out-of-date and
// missing-voice marks from GET affected; then what the script in use says there that is not among them yet. Lines are added,
// edited, removed and ordered through the field ops line.add / line.set / line.remove. No voice is made here: the words
// are copied for ElevenLabs, and the file it gives is dropped on its line, which lays it on the scene's cut.

import { act } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, section, errorText, moreMenu, toast } from "../ui.js";
import { activityItem } from "../activity.js";
import { openLineAdd, openLineForm } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";
import { say, titleOf } from "../names.js";
import { stateSays } from "../kinds.js";
import { copyItem, removeItem } from "../things.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const SOUND = /\.(wav|mp3|flac|ogg|m4a)$/i;

/** linesPart(ctx, title, who) -> {el, load(scene)}: the part is reread for a scene on every load. who: one speaker's lines alone. */
export function linesPart(ctx, title = "Lines", who = null) {
  const el = h("div", { class: "ln", on: { // a file dropped beside a line must not open in the browser
    dragover: (e) => e.preventDefault(),
    drop: (e) => { e.preventDefault(); if (e.dataTransfer.files.length && !e.target.closest(".ln-row")) toast("Drop it on the line it speaks.", "info"); },
  } });
  const P = { scene: null, seq: 0, busy: false };
  const out = h("div", { class: "fm-out" });

  async function load(scene) {
    if (scene) P.scene = scene;
    if (!P.scene) return;
    const seq = ++P.seq;
    let model;
    let aff;
    try {
      [model, aff] = await Promise.all([api.model(ctx.project, ctx.film), api.affected(ctx.project)]);
    } catch (e) {
      if (seq === P.seq) clear(el).appendChild(h("div", { class: "hint red" }, `The lines could not be read: ${errorText(e)}`));
      return;
    }
    if (seq !== P.seq || !el.isConnected) return;
    paint(model, aff);
  }

  async function move(ln, pos) {
    if (P.busy) return;
    P.busy = true;
    clear(out);
    const res = await runOp(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, pos }, { host: out });
    if (res) clear(out); // the new order is the answer; a refusal stays
    P.busy = false;
    P.refocus = ln.id; // the moved line keeps the cursor
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load();
  }

  /** The script's lines that wait become spoken lines of the scene, in their order. False when one was refused. */
  async function takeIn(waiting) {
    for (const x of waiting) {
      const res = await runOp(ctx.project, { op: "line.add", scene: P.scene, who: x.who, text: x.text }, { host: out });
      if (!res) return false;
      x.id = String((res.change && res.change.item) || "").split("/").pop();
    }
    clear(out);
    return true;
  }

  /** Lay a file on the scene's cut as the sound of a line; the ones it had before go silent. */
  async function addSound(ln, had, waiting, file) {
    if (!file) return;
    if (P.busy) return void toast("The last change is still being saved: drop it again in a moment.", "info");
    if (!SOUND.test(file.name)) return void toast("A sound file is needed: mp3, wav, flac, ogg or m4a.", "error");
    P.busy = true;
    clear(out).appendChild(h("div", { class: "small muted" }, `Adding ${file.name}...`));
    let done = false;
    try {
      if (ln.id || await takeIn(waiting)) {
        const up = await api.uploadBeside(ctx.project, file);
        const at = Number(ln.at_s) || 0;
        await api.audioAdd(ctx.project, { scene: P.scene, file: up.file.path, kind: "voice", line: ln.id, at });
        for (const a of had) if (!a.mute) await api.audioSet(ctx.project, { scene: P.scene, id: a.id, mute: true });
        done = true;
        toast(`${file.name} is added. It starts at ${fmt.tc(at)} on the cut${ln.at_s === null || ln.at_s === undefined || ln.at_s === "" ? "; drag it there to where it is said" : ""}.`, "ok", 8000);
      }
    } catch (e) {
      clear(out).appendChild(h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
    }
    if (done) clear(out);
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load(); // busy until the rows are the new ones: a drop on an old row would not know this sound
    P.busy = false;
  }

  /** A row a sound file can be dropped on, and its two presses: the words out, the file in. */
  function speakable(ln, had, waiting, ...inside) {
    const input = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
      on: { change: () => { const f = input.files[0]; input.value = ""; addSound(ln, had, waiting, f); } } });
    const copy = button(act("copy_text", "Copy the words"), { small: true, onClick: async () => {
      try {
        await navigator.clipboard.writeText(ln.text || "");
        toast("The words are copied.", "ok");
      } catch {
        toast("The browser would not copy them: select them in the row.", "error");
      }
    } });
    const row = h("li", { class: "ln-row", dataset: { line: ln.id || "" }, on: {
      dragenter: (e) => { e.preventDefault(); row.classList.add("over"); },
      dragleave: (e) => { if (!row.contains(e.relatedTarget)) row.classList.remove("over"); },
      drop: (e) => { row.classList.remove("over"); addSound(ln, had, waiting, e.dataTransfer.files[0]); },
    } }, inside, h("div", { class: "row wrap ln-acts" }, copy,
      button(act("upload", had.length ? "Replace its sound" : "Add its sound"), { small: true, title: "Choose the file, or drop it on this line", onClick: () => input.click() }), input));
    return row;
  }

  function paint(model, aff) {
    const sc = arr(model && model.scenes).find((x) => x.sid === P.scene);
    const lines = sc ? arr(sc.lines) : [];
    const waiting = sc ? arr(sc.script_lines) : [];
    const its = (ln) => !who || ln.who === who;
    const sounds = sc ? arr(sc.audio).filter((a) => a && a.made_from && typeof a.made_from === "object") : [];
    const cast = new Map(arr(model && model.cast).map((c) => [c.name, c]));
    const soundsOf = (id) => sounds.filter((a) => a.made_from.line === id);
    const marksOf = (key) => arr(aff && aff.affected).filter((x) => x.item === key && ["stale-voice", "missing"].includes(x.kind));
    const active = document.activeElement;
    const focusKey = active && el.contains(active) ? active.dataset.focus : null;
    const after = () => { load(); };

    const rows = lines.map((ln, i) => {
      if (!its(ln)) return null;
      const key = `line:${P.scene}/${ln.id}`;
      const marks = marksOf(key).filter((m) => m.kind !== "missing"); // the missing voice is said beside the speaker
      const own = !!ln.voice_id;
      const speaker = cast.get(ln.who);
      const voiceName = !own && speaker && speaker.voice_name ? ` (${speaker.voice_name})` : "";
      const voice = ln.voice
        ? h("span", { class: "small" }, h("span", { class: "mono" }, ln.voice), voiceName, own ? h("span", { class: "pill draft", title: "This line has its own voice, over the speaker's" }, "own voice") : h("span", { class: "faint" }, " from the cast"))
        : soundsOf(ln.id).length ? null : h("span", { class: "small faint" }, "no voice yet");
      const edit = button(act("write"), { small: true, onClick: () => openLineForm(ctx, P.scene, ln.id, after) });
      edit.dataset.focus = `${ln.id}-edit`;
      return speakable(ln, soundsOf(ln.id), waiting,
        h("div", { class: "row wrap ln-head" },
          h("strong", {}, `${i + 1}. ${ln.who || "No speaker"}`),
          ln.at_s !== null && ln.at_s !== undefined && ln.at_s !== "" ? h("span", { class: "small muted mono" }, fmt.tc(Number(ln.at_s))) : null,
          voice,
          stateSays(key),
          h("span", { class: "spacer" }),
          edit, moreMenu("this line", [!who && i > 0 ? [act("move_earlier"), () => move(ln, i)] : null, !who && i < lines.length - 1 ? [act("move_later"), () => move(ln, i + 2)] : null, activityItem(ctx, key, "this line"),
            copyItem(ctx, { op: "line.copy", scene: P.scene, id: ln.id }), removeItem(ctx, "line", key, { op: "line.remove", scene: P.scene, id: ln.id, with_audio: true })])),
        h("div", { class: "ln-text" }, ln.text || ""),
        ln.note ? h("div", { class: "small muted" }, say(ln.note, P.scene)) : null,
        soundsOf(ln.id).length
          ? h("div", { class: "row wrap small" }, soundsOf(ln.id).filter((a) => !a.mute || soundsOf(ln.id).length === 1).map((a) =>
              h("span", { class: "row wrap ln-sound" }, a.file && a.file.exists && a.file.url ? h("audio", { src: a.file.url, controls: true, preload: "none" }) : null,
                a.label ? `${a.label}, ` : "", `on the cut at ${fmt.tc(Number(a.at_s) || 0)}`,
                a.made_from.current === false ? h("span", { class: "small muted" }, "made from earlier words or another voice") : null)))
          : null,
        marks.length ? h("ul", { class: "ln-why" }, marks.map((m) => h("li", { class: "small faint" }, say(m.text || m.kind)))) : null);
    });

    for (const x of waiting) if (its(x)) rows.push(speakable(x, [], waiting,
      h("div", { class: "row wrap ln-head" }, h("strong", {}, x.who), h("span", { class: "small faint" }, "from the script")),
      h("div", { class: "ln-text" }, x.text)));

    if (who) return void add(clear(el), h("h2", {}, title), h("ol", { class: "ln-list" }, rows), out);
    clear(el).appendChild(section(title, {
      count: rows.length,
      actions: [
        rows.length ? button(act("start", "Speak these lines"), { small: true, title: "Check a voice run for this scene's lines: shows the characters it costs first", onClick: async () => {
          if (waiting.length && !(await takeIn(waiting))) return;
          if (waiting.length) load();
          openRun(ctx, { kind: "voice", item: P.scene, label: titleOf(`scene:${P.scene}`) });
        } }) : null,
        button(act("new", "New line"), { small: true, onClick: () => openLineAdd(ctx, P.scene, after) }),
      ],
    },
    rows.length ? h("ol", { class: "ln-list" }, rows) : h("p", { class: "muted" }, "Nobody speaks in it."),
    out));
    const tries = P.refocus ? [`${P.refocus}-edit`] : focusKey ? [focusKey] : [];
    P.refocus = null;
    for (const k of tries) {
      const back = el.querySelector(`[data-focus="${CSS.escape(k)}"]`);
      if (back && !back.disabled) {
        back.focus();
        break;
      }
    }
  }

  return { el, load };
}
