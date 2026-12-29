// barsheet: a scene's spoken lines (on the Script step, one part per scene; on a voice's page, one speaker's). Each line is a
// record in its place: choosing its row opens its form there (speaker, words, voice, time, delivery), with its own Update,
// Cancel and Delete. After the lines stands what the script in use says there that is not among them yet. Its sound is a
// reference, put on and taken off at once. No voice is made here: the words are copied for ElevenLabs, and the file it gives is
// dropped on its line: that is the line's recording, which the takes that film it send. It is on no cut unless a press lays it there.

import { act, icon } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, section, errorText, modal, moreMenu, toast } from "../ui.js";
import { activityItem } from "../activity.js";
import { openLineAdd, NARRATOR } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";
import { say, titleOf } from "../names.js";
import { fieldOf, flag, mark, markOf } from "../kinds.js";
import { copyItem, removeItem } from "../things.js";
import { stepHref } from "../nav.js";
import { afterSave, press as pressOf } from "../bar.js";
import { redraw, props, formOf, chooseFirst } from "../thing.js";
import { heldKeys } from "../kept.js";
import { cutFor, sentWith } from "./recordings.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const SOUND = /\.(wav|mp3|flac|ogg|m4a)$/i;
const NOT_YET = "It stands in the script only. It becomes a line of its own with a sound, or when the lines are spoken; until then its words are changed in the script.";

const FORMS = new Map(); // "<world>|line:<scene>/<id>" -> {F, paint}: what is changed and not saved is there again when the line is opened again
function formFor(ctx, key) {
  const at = `${ctx.project}|${key}`;
  if (!FORMS.has(at)) {
    const x = { F: formOf(ctx, { said: "Line updated." }), paint: null };
    x.F.onChange(() => x.paint && x.paint());
    FORMS.set(at, x);
  }
  return FORMS.get(at);
}

/** Whether a line's form holds something changed and not saved: open or closed, typed before a reload too. */
function unsaved(ctx, key) {
  const x = FORMS.get(`${ctx.project}|${key}`);
  return Boolean(x && x.F.unsaved()) || heldKeys(`${ctx.project}|${key}|`).length > 0;
}
/** Why the words or the sound of these lines go nowhere now, "" when they can. */
function unsavedWhy(ctx, keys) {
  const left = keys.filter((key) => unsaved(ctx, key)).map(titleOf);
  return left.length ? `${act("update_line").words} first, or ${act("cancel").words}. Changed and not saved: ${left.join(", ")}.` : "";
}

/** linesPart(ctx, title, who) -> {el, load(scene, open), fields()}: the part is reread for a scene on every load; open: the line whose form
    stands open then (`line:<scene>/<id>`). who: one speaker's lines alone.
    fields: those of the line that is open, for Ask AI. */
export function linesPart(ctx, title = "Lines", who = null) {
  const el = h("div", { class: "ln", on: { // a file dropped beside a line must not open in the browser
    dragover: (e) => e.preventDefault(),
    drop: (e) => { e.preventDefault(); if (e.dataTransfer.files.length && !e.target.closest(".ln-row")) toast("Drop it on the line it speaks.", "info"); },
  } });
  const P = { scene: null, seq: 0, busy: false, open: null, model: null, aff: null, voices: null, reread: false, held: [] };
  const out = h("div", { class: "fm-out" });

  async function load(scene, open) {
    if (scene) P.scene = scene;
    if (open) P.open = open;
    if (!P.scene) return;
    const seq = ++P.seq;
    let read;
    try {
      read = await Promise.all([api.model(ctx.project, ctx.film), api.affected(ctx.project), (!P.reread && P.voices) || api.voices().then((v) => arr(v.voices).filter((x) => x && x.id), () => [])]);
    } catch (e) {
      if (seq !== P.seq) return;
      el.dataset.sig = "";
      clear(el).appendChild(h("div", { class: "hint red" }, `The lines could not be read: ${errorText(e)}`));
      return;
    }
    if (seq !== P.seq || !el.isConnected) return;
    [P.model, P.aff, P.voices] = read;
    P.reread = false;
    paint();
  }

  /** One thing at a time, and the lines read again after it. A refusal is said under them. */
  async function press(work) {
    if (P.busy) return void toast("The last change is still being saved. Try again in a moment.", "info");
    P.busy = true;
    clear(out);
    try {
      await work();
    } catch (e) {
      add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
    }
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load(); // busy until the rows are the new ones: a drop on an old row would not know what it has now
    P.busy = false;
  }

  const set = (ln, body) => api.set(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, ...body });
  const move = (ln, pos) => press(async () => {
    P.refocus = ln.id; // the moved line keeps the cursor
    afterSave(ctx, await set(ln, { pos }), "Moved.");
  });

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
  function addSound(ln, had, waiting, file) {
    if (!file) return;
    if (!SOUND.test(file.name)) return void toast("A sound file is needed: mp3, wav, flac, ogg or m4a.", "error");
    let refused = null;
    press(async () => {
      add(out, h("div", { class: "small muted" }, `Adding ${file.name}...`));
      if (!ln.id && !await takeIn(waiting)) { refused = [...out.childNodes]; return; }
      const up = await api.uploadBeside(ctx.project, file);
      const res = await set(ln, { clip: up.file.path });
      const heard = had.filter((a) => !a.mute);
      if (heard.length) await onCut(ln.id, heard);
      clear(out);
      afterSave(ctx, res, `Attached. ${heard.length ? "The cut plays it in place of the one before. " : ""}${sentWith(res)}`);
    }).then(() => { if (refused) add(clear(out), refused); });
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

  const assets = (item) => ctx.navigate(stepHref(ctx.project, ctx.film, "assets", item));

  /** Attach: a file that holds the line alone, or a piece of a longer recording. key: the line as the recording's page names it. */
  function attach(ln, had, waiting, key) {
    const input = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
      on: { change: () => { const f = input.files[0]; m.close(); addSound(ln, had, waiting, f); } } });
    const way = (label, words, onClick) => h("div", { class: "row wrap" }, button(label, { onClick }), h("span", { class: "muted" }, words));
    const m = modal({ title: "Attach a sound to this line", body: [
      way(act("upload", "Choose a File"), "It holds this line alone.", () => input.click()), input,
      way(act("cut_line", "Cut It from a Recording"), "Opens the recordings: you mark where the line is said.", () => { m.close(); cutFor(key); assets("recording"); })],
    actions: [{ label: act("cancel"), kind: "ghost" }] });
  }

  async function copyWords(text) {
    try {
      await navigator.clipboard.writeText(text || "");
      toast("The words are copied.", "ok");
    } catch {
      toast("The browser would not copy them: select them in the row.", "error");
    }
  }

  const small = (name, why, title, onClick) => button(act(name), { small: true, disabled: Boolean(why), title: why || title, onClick });

  /** A press that sends what is saved of these lines somewhere: off while one of them is changed and not saved (hold). */
  function sends(b, keys) {
    P.held.push({ b, keys, disabled: b.disabled, title: b.title });
    return b;
  }
  function hold() {
    for (const { b, keys, disabled, title } of P.held) {
      const why = disabled ? "" : unsavedWhy(ctx, keys);
      Object.assign(b, { disabled: disabled || Boolean(why), title: why || title });
    }
  }

  /** The sound of an open line, and the presses on it: always the same ones. at: the line as the recording's page names it. */
  function soundOf(ln, had, waiting, at, key) {
    const heard = had.find((a) => !a.mute && a.file && a.file.exists);
    const no = ln.recording ? "" : "No sound is attached to this line.";
    return h("div", { class: "props" }, h("div", { class: "props-l", title: fieldOf("line", "clip").help }, fieldOf("line", "clip").label), h("div", { class: "props-v" },
      ln.recording ? player(ln) : h("div", { class: "props-say muted" }, "None"),
      h("div", { class: "row wrap ln-acts" },
        small("attach", "", "A file that holds this line alone, or a piece of a recording. You can drop a file on the line too.", () => attach(ln, had, waiting, at)),
        small("detach", no, "Takes it off the line: no take sends it any more. The file stays.", () => press(async () => afterSave(ctx, await set(ln, { clip: "" }), "Removed. No take sends it any more."))),
        small("trim_sound", no, "Opens it on the wave, to move where it starts and ends", () => { cutFor(at); assets(`library:${ln.recording.id}`); }),
        sends(small("put_on_cut", no || (heard ? "A sound of this line is on the cut already." : ""), "Lays it where the line is said", () => press(async () => { const at = await onCut(ln.id); toast(`It is on the cut at ${fmt.tc(at)}.`, "ok"); })), [key]),
        sends(small("send_sound", ln.recording ? "The takes that film this line send its sound already." : heard ? "" : "No sound of this line is on the cut.", "The sound it has on the cut becomes its recording, which its takes send", () => press(async () => { const res = await set(ln, { clip: heard.file.path }); afterSave(ctx, res, `Attached. ${sentWith(res)}`); })), [key]))));
  }

  const player = (ln) => h("div", { class: "row wrap small ln-sound" }, ln.recording.file && ln.recording.file.exists ? h("audio", { src: ln.recording.file.url, controls: true, preload: "none" }) : h("span", { class: "red" }, "its file is not there"),
    `Its recording${ln.recording.seconds ? `, ${Math.round(ln.recording.seconds * 10) / 10} s` : ""}`);

  /** The form of an open line. */
  function formRows(ln, key, F) {
    const row = (k, kind, more = {}) => ({ key: k, kind, value: ln[k] || "", body: (v) => ({ op: "line.set", scene: P.scene, id: ln.id, [k]: v }), ...more });
    const speakers = [...arr(P.model.cast).map((c) => [c.name, c.name]), [NARRATOR, NARRATOR]];
    return props(ctx, key, [
      row("who", "select", { options: speakers }),
      row("text", "area", { parse: (v) => { if (!v) throw new Error("A line needs words. Delete Line takes it away."); return v; } }),
      P.voices.length ? row("voice_id", "select", { options: [["", "The speaker's own"], ...P.voices.map((v) => [v.id, v.name || v.id])] }) : row("voice_id", "text"),
      row("at", "num", { value: ln.at_s ?? "", parse: (v) => { if (v === "") return ""; const n = Number(String(v).replace(",", ".")); if (!(n >= 0)) throw new Error("The start is a number of seconds, or empty."); return n; } }),
      row("note", "text")], F);
  }

  /** Update, Cancel and Delete beside an open line. x: its form, null for one the script alone has. */
  function formActs(ln, key, x) {
    const update = pressOf({ label: act("update_line"), key: "update", kind: "small primary", onClick: async () => { await x.F.save(); await load(); } });
    const cancel = pressOf({ label: act("cancel"), key: "cancel", kind: "small", onClick: () => x.F.cancel() });
    for (const [b, k] of [[update, "update"], [cancel, "cancel"]]) b.dataset.key = `${key}:${k}`;
    const sync = () => {
      const busy = Boolean(x) && x.F.busy();
      const none = !x ? NOT_YET : busy ? "It is being saved." : x.F.dirty() ? "" : "Nothing is changed";
      const wait = none || x.F.ready() ? none : chooseFirst(x.F.clashes());
      Object.assign(update, { disabled: Boolean(wait), title: wait });
      Object.assign(cancel, { disabled: Boolean(none), title: none });
      hold();
    };
    if (x) x.paint = sync;
    sync();
    const gone = x && removeItem(ctx, "line", key, { op: "line.remove", scene: P.scene, id: ln.id, with_audio: true })[1];
    return h("div", { class: "row wrap ln-acts" }, update, cancel,
      small("delete_line", x ? "" : "It stands in the script only: take it out of the text there.", "Its sounds on the cut go with it. Undo brings both back.", () => press(gone)));
  }

  /** One line. at: where it stands among the scene's; -1 for one the script alone has. */
  function lineRow({ ln, at, key, lines, waiting, had, marks, voice }) {
    const isOpen = P.open === key;
    const x = ln.id ? formFor(ctx, key) : null;
    const toggle = () => { P.open = isOpen ? null : key; paint(); };
    const kept = x && !isOpen && unsaved(ctx, key);
    const none = () => {};
    const step = (name, to, why) => [act(name), why ? none : () => move(ln, to), why];
    const more = ln.id ? moreMenu("this line", [
      step("move_earlier", at, who ? "The order is changed on the Script page." : at > 0 ? "" : "It is the first line."),
      step("move_later", at + 2, who ? "The order is changed on the Script page." : at < lines.length - 1 ? "" : "It is the last line."),
      activityItem(ctx, key, "this line"), copyItem(ctx, { op: "line.copy", scene: P.scene, id: ln.id })]) : null;
    const row = h("li", { class: `ln-row${isOpen ? " open" : ""}`, dataset: { line: ln.id || "" }, on: {
      dragenter: (e) => { e.preventDefault(); row.classList.add("over"); },
      dragleave: (e) => { if (!row.contains(e.relatedTarget)) row.classList.remove("over"); },
      drop: (e) => { row.classList.remove("over"); addSound(ln, had, waiting, e.dataTransfer.files[0]); },
    } },
    h("div", { class: "row wrap ln-head" }, ln.id ? mark(key, true) : markOf("line", "not_recorded"),
      h("button", { type: "button", class: "linkish ln-open", dataset: { key: `open:${key}` }, attrs: { "aria-expanded": String(isOpen) }, on: { click: toggle } }, h("strong", {}, `${ln.id ? `${at + 1}. ` : ""}${ln.who || "No speaker"}`)),
      ln.id ? null : h("span", { class: "small faint" }, "from the script"),
      (ln.at_s ?? "") !== "" ? h("span", { class: "small muted mono" }, fmt.tc(Number(ln.at_s))) : null, voice,
      kept ? h("span", { class: "small muted" }, "Changed, not saved") : null,
      h("span", { class: "spacer" }), sends(button(act("copy_text"), { small: true, title: "Copies the words, for ElevenLabs", onClick: () => copyWords(ln.text) }), [key]), more),
    isOpen && x ? formRows(ln, key, x.F) : h("div", { class: "ln-text", on: { click: toggle } }, ln.text || ""),
    !isOpen && ln.note ? h("div", { class: "small muted" }, say(ln.note, P.scene)) : null,
    isOpen ? [formActs(ln, key, x), soundOf(ln, had, waiting, ln.id ? `${P.scene}/${ln.id}` : `${P.scene}|${waiting.indexOf(ln)}`, key)] : ln.recording ? player(ln) : null,
    had.length ? h("div", { class: "row wrap small" }, had.filter((a) => !a.mute || had.length === 1).map((a) =>
      h("span", { class: "row wrap ln-sound" }, a.file && a.file.exists && a.file.url ? h("audio", { src: a.file.url, controls: true, preload: "none" }) : null,
        a.label ? `${a.label}, ` : "", `on the cut at ${fmt.tc(Number(a.at_s) || 0)}`,
        a.made_from.current === false ? h("span", { class: "small muted" }, "made from earlier words or another voice") : null))) : null,
    marks.length ? h("ul", { class: "ln-why" }, marks.map((m) => h("li", { class: "small faint" }, say(m.text || m.kind)))) : null);
    return row;
  }

  function paint() {
    const sc = arr(P.model && P.model.scenes).find((x) => x.sid === P.scene);
    const lines = sc ? arr(sc.lines) : [];
    const waiting = sc ? arr(sc.script_lines).map((x) => ({ ...x })) : []; // takeIn writes their ids on them
    const its = (ln) => !who || ln.who === who;
    const sounds = sc ? arr(sc.audio).filter((a) => a && a.made_from && typeof a.made_from === "object") : [];
    const cast = new Map(arr(P.model && P.model.cast).map((c) => [c.name, c]));
    const marks = arr(P.aff && P.aff.affected).filter((x) => String(x.item).startsWith(`line:${P.scene}/`) && x.kind === "stale-voice"); // the missing voice is said beside the speaker
    const voiceOf = (ln, had) => {
      const own = !!ln.voice_id;
      const speaker = cast.get(ln.who);
      return ln.voice ? h("span", { class: "small" }, h("span", { class: "mono" }, ln.voice), !own && speaker && speaker.voice_name ? ` (${speaker.voice_name})` : "",
        own ? h("span", { class: "pill draft", title: "This line has its own voice, over the speaker's" }, "own voice") : h("span", { class: "faint" }, " from the cast"))
        : ln.recording || had.length ? null : h("span", { class: "st" }, icon("voice"), flag("none", "No voice yet"));
    };
    const rows = () => [...lines.map((ln, at) => {
      if (!its(ln)) return null;
      const key = `line:${P.scene}/${ln.id}`;
      const had = sounds.filter((a) => a.made_from.line === ln.id);
      return lineRow({ ln, at, key, lines, waiting, had, marks: marks.filter((m) => m.item === key), voice: voiceOf(ln, had) });
    }), ...waiting.map((x, i) => (its(x) ? lineRow({ ln: x, at: -1, key: `script:${P.scene}/${i}`, lines, waiting, had: [], marks: [], voice: null }) : null))].filter(Boolean);
    const addLine = () => button(act("add_line"), { small: true, onClick: () => openLineAdd(ctx, P.scene, (id) => { P.reread = true; P.open = `line:${P.scene}/${id}`; load(); }, who || "") });
    const keys = lines.map((ln) => `line:${P.scene}/${ln.id}`);
    const drafts = keys.map((key) => P.open !== key && unsaved(ctx, key));

    redraw(el, [title, lines, waiting, sounds, marks, [...cast.values()].map((c) => [c.name, c.voice_name]), P.voices, P.open, drafts], () => {
      P.held = [];
      const all = rows();
      const list = all.length ? h("ol", { class: "ln-list" }, all) : h("p", { class: "muted" }, "Nobody speaks in it.");
      if (who) return [h("h2", {}, title), list, h("div", { class: "row ln-acts" }, addLine()), out];
      return section(title, { count: all.length, actions: [
        sends(small("speak_lines", all.length ? "" : "Nobody speaks in it.", "Shows the characters it costs first. Nothing starts yet.", async () => {
          if (waiting.length && !(await takeIn(waiting))) return;
          if (waiting.length) load();
          openRun(ctx, { kind: "voice", item: P.scene, label: titleOf(`scene:${P.scene}`) });
        }), keys), addLine()] }, list, out);
    });
    hold();
    const back = P.refocus ? [...el.querySelectorAll("[data-key]")].find((x) => x.dataset.key === `open:line:${P.scene}/${P.refocus}`) : null;
    P.refocus = null;
    if (back) back.focus();
  }

  const fields = () => {
    const x = P.open && FORMS.get(`${ctx.project}|${P.open}`);
    return x && el.isConnected ? x.F.fields().map((f) => ({ ...f, key: `${P.open}:${f.key}`, label: `${titleOf(P.open)}, ${f.label}` })) : [];
  };
  return { el, load, fields };
}
