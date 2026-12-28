// barsheet: a scene's spoken lines (on the Script step, one part per scene). Each line: speaker (cast or narrator),
// text, the voice it is spoken with (its own override marked, else the speaker's), time, note, and the out-of-date and
// missing-voice marks from GET affected; then what the script in use says there that is not among them yet. Lines are added,
// edited, removed and ordered through the field ops line.add / line.set / line.remove. No voice is made here: the words
// are copied for ElevenLabs, and the file it gives is dropped on its line: that is the line's recording, which the runs that
// film it send. It is on no cut unless More lays it there.

import { act, icon } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, section, errorText, moreMenu, toast } from "../ui.js";
import { activityItem } from "../activity.js";
import { openLineAdd, openLineForm } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";
import { say, titleOf } from "../names.js";
import { flag, mark, markOf } from "../kinds.js";
import { copyItem, removeItem } from "../things.js";
import { stepHref } from "../nav.js";
import { afterSave } from "../bar.js";
import { cutFor, sentWith } from "./recordings.js";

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

  /** A sound that holds the line alone becomes its recording. One that is heard on the cut already gives its place there to it. */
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
        const res = await api.set(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, clip: up.file.path });
        const heard = had.filter((a) => !a.mute);
        if (heard.length) await onCut(ln.id, heard);
        done = true;
        afterSave(ctx, res, `Saved. ${heard.length ? "The cut plays it in place of the one before. " : ""}${sentWith(res)}`);
      }
    } catch (e) {
      clear(out).appendChild(h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
    }
    if (done) clear(out);
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load(); // busy until the rows are the new ones: a drop on an old row would not know this sound
    P.busy = false;
  }

  /** The line's recording laid on the cut, where the line is said, or where the sounds were that it takes the place of. */
  async function onCut(id, before = []) {
    const model = await api.model(ctx.project, ctx.film);
    const ln = arr((arr(model.scenes).find((x) => x.sid === P.scene) || {}).lines).find((x) => x.id === id);
    const at = before.length ? Number(before[0].at_s) || 0 : Number(ln.at_s) || 0;
    await api.audioAdd(ctx.project, { scene: P.scene, file: ln.recording.file.path, kind: "voice", line: id, at });
    for (const a of before) await api.audioSet(ctx.project, { scene: P.scene, id: a.id, mute: true });
    return at;
  }

  async function press(work) {
    if (P.busy) return;
    P.busy = true;
    clear(out);
    try {
      await work();
    } catch (e) {
      clear(out).appendChild(h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
    }
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load();
    P.busy = false;
  }

  /** What More has for a line's sound. */
  function soundItems(ln, had) {
    const heard = had.find((a) => !a.mute && a.file && a.file.exists);
    const go = (item) => ctx.navigate(stepHref(ctx.project, ctx.film, "assets", item));
    return ln.recording ? [
      heard ? null : [act("add", "Put it on the cut too"), () => press(async () => { const at = await onCut(ln.id); toast(`It is on the cut at ${fmt.tc(at)}.`, "ok"); })],
      [act("remove", "Take its recording off"), () => press(async () => afterSave(ctx, await api.set(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, clip: "" }), "Saved. No take sends it any more."))]]
      : [heard ? [act("use", "Send its sound with the takes"), () => press(async () => { const res = await api.set(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, clip: heard.file.path }); afterSave(ctx, res, `Saved. ${sentWith(res)}`); })] : null,
        [act("cut_line", "Cut it from a recording"), () => { cutFor(`${P.scene}/${ln.id}`); go("recording"); }]];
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
      ln.recording ? button(act("cut_line", "Trim it"), { small: true, title: "Opens it on the wave, to move where it starts and ends", onClick: () => { cutFor(`${P.scene}/${ln.id}`); ctx.navigate(stepHref(ctx.project, ctx.film, "assets", `library:${ln.recording.id}`)); } }) : null,
      button(act("upload", ln.recording || had.length ? "Replace its sound" : "Add its sound"), { small: true, title: "Choose a file that holds this line alone, or drop it here", onClick: () => input.click() }), input));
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
        : ln.recording || soundsOf(ln.id).length ? null : h("span", { class: "st" }, icon("voice"), flag("none", "No voice yet"));
      const edit = button(act("write"), { small: true, onClick: () => openLineForm(ctx, P.scene, ln.id, after) });
      edit.dataset.focus = `${ln.id}-edit`;
      return speakable(ln, soundsOf(ln.id), waiting,
        h("div", { class: "row wrap ln-head" },
          mark(key, true), h("strong", {}, `${i + 1}. ${ln.who || "No speaker"}`),
          ln.at_s !== null && ln.at_s !== undefined && ln.at_s !== "" ? h("span", { class: "small muted mono" }, fmt.tc(Number(ln.at_s))) : null,
          voice,
          h("span", { class: "spacer" }),
          edit, moreMenu("this line", [!who && i > 0 ? [act("move_earlier"), () => move(ln, i)] : null, !who && i < lines.length - 1 ? [act("move_later"), () => move(ln, i + 2)] : null, ...soundItems(ln, soundsOf(ln.id)), activityItem(ctx, key, "this line"),
            copyItem(ctx, { op: "line.copy", scene: P.scene, id: ln.id }), removeItem(ctx, "line", key, { op: "line.remove", scene: P.scene, id: ln.id, with_audio: true })])),
        h("div", { class: "ln-text" }, ln.text || ""),
        ln.note ? h("div", { class: "small muted" }, say(ln.note, P.scene)) : null,
        ln.recording ? h("div", { class: "row wrap small ln-sound" }, ln.recording.file && ln.recording.file.exists ? h("audio", { src: ln.recording.file.url, controls: true, preload: "none" }) : h("span", { class: "red" }, "its file is not there"),
          `Its recording${ln.recording.seconds ? `, ${Math.round(ln.recording.seconds * 10) / 10} s` : ""}`) : null,
        soundsOf(ln.id).length
          ? h("div", { class: "row wrap small" }, soundsOf(ln.id).filter((a) => !a.mute || soundsOf(ln.id).length === 1).map((a) =>
              h("span", { class: "row wrap ln-sound" }, a.file && a.file.exists && a.file.url ? h("audio", { src: a.file.url, controls: true, preload: "none" }) : null,
                a.label ? `${a.label}, ` : "", `on the cut at ${fmt.tc(Number(a.at_s) || 0)}`,
                a.made_from.current === false ? h("span", { class: "small muted" }, "made from earlier words or another voice") : null)))
          : null,
        marks.length ? h("ul", { class: "ln-why" }, marks.map((m) => h("li", { class: "small faint" }, say(m.text || m.kind)))) : null);
    });

    for (const x of waiting) if (its(x)) rows.push(speakable(x, [], waiting,
      h("div", { class: "row wrap ln-head" }, markOf("line", "not_recorded"), h("strong", {}, x.who), h("span", { class: "small faint" }, "from the script")),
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
