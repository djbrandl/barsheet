// barsheet: the film's finished song, a sound file on the film, with its two presses, Attach and Remove. Idea shows it beside the idea, and the
// film's home shows the same where nothing is on the strip yet: one box, one way to send a file and to set it on the film.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, attempt, modal, refusalWords, spinner, toast } from "./ui.js";
import { toastUndo } from "./activity.js";

const AUDIO_NAME = /\.(wav|mp3|flac|ogg|m4a)$/i;
const arr = (x) => (Array.isArray(x) ? x : []);
const none = () => {};

/** Whether what is dragged over the page is a file. */
export const carriesFiles = (e) => !!e.dataTransfer && [...(e.dataTransfer.types || [])].includes("Files");

/**
 * host: {ctx(), film(): its id, song(): {label, seconds, file} or null, on(): whether its page is still open, after(): the page read again,
 * where: the place a file can be dropped, "on this page"}. -> {el, paint(): as the song is now, take(files): the first of them is the song}.
 */
export function songBox(host) {
  const el = h("div", { class: "st-song" });
  let busy = "";
  let state = null;

  /** From a file on this PC: sent to the world, then set on the film. Nothing else has to be there yet. */
  async function take(files) {
    const f = files[0];
    if (!f || busy) return;
    if (!AUDIO_NAME.test(f.name)) return void toast("That is not a sound file. A song is a wav, mp3, flac, ogg or m4a.", "error");
    busy = "Sending 0%";
    paint();
    try {
      const sent = await api.uploadBeside(host.ctx().project, f, (x) => {
        busy = `Sending ${Math.round(x * 100)}%`;
        if (state) state.textContent = busy;
      });
      await set(sent.file.path);
    } catch (e) {
      toast(refusalWords(e), "error");
    }
    busy = "";
    if (host.on()) paint();
  }

  async function set(file) {
    const res = await api.filmSong(host.ctx().project, { film: host.film(), file });
    toastUndo(host.ctx(), file ? "The song is on the film. It plays under every scene on Cut." : "The song is off the film. Its file stays.", { n: res.n });
    if (host.on()) await host.after();
  }

  /** The sound files that wait in the world's inbox, to be used without sending them again. */
  async function waiting() {
    const refs = await api.refs(host.ctx().project, host.film());
    return arr(refs && refs.inbox).filter((f) => f && f.exists && f.kind === "audio" && f.path);
  }

  /** Attach: a file of this PC, or a sound that waits in the world's inbox. */
  function attach() {
    const list = h("div", { class: "col" });
    const picker = h("input", { type: "file", accept: ".wav,.mp3,.flac,.ogg,.m4a", class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" },
      on: { change: () => { const files = [...picker.files]; m.close(); take(files); } } });
    const m = modal({ title: "Attach the film's song", body: [
      h("div", { class: "row wrap" }, button(act("upload", "Choose a File"), { onClick: () => picker.click() }), h("span", { class: "muted" }, `or drop one ${host.where}`), picker), list],
    actions: [{ label: act("cancel"), kind: "ghost" }] });
    waiting().then((found) => {
      if (found.length) add(list, h("div", { class: "small muted" }, "Sound already in this world's inbox"),
        found.map((f) => h("div", { class: "row wrap" }, h("span", { class: "truncate" }, f.name), button(act("attach"), { small: true, onClick: () => { m.close(); attempt(() => set(f.path)); } }))));
    }, none); // choosing a file still works
  }

  /** The finished song of the film, and the two presses on it. */
  function paint() {
    const song = host.song();
    const f = song && song.file;
    state = busy ? h("span", { class: "muted", attrs: { role: "status" } }, busy) : null;
    add(clear(el),
      busy ? h("div", { class: "row" }, spinner(), state)
        : !song ? h("p", { class: "muted" }, `No song file is attached. You can drop one ${host.where}.`)
          : [h("div", { class: "row wrap" }, h("span", { class: "st-song-name" }, song.label),
            song.seconds ? h("span", { class: "small muted" }, `${Math.floor(song.seconds / 60)}:${String(Math.floor(song.seconds % 60)).padStart(2, "0")}`) : null),
          f && f.exists && f.url ? h("audio", { src: f.url, controls: true, preload: "metadata" }) : h("p", { class: "small red" }, "Its file is not on this PC."),
          h("p", { class: "small muted" }, "It plays under every scene on Cut.")],
      h("div", { class: "row wrap" },
        button(act("attach"), { small: true, disabled: Boolean(busy), title: busy ? "A file is being sent." : "A sound file of yours. It takes the place of the one there is.", onClick: attach }),
        button(act("detach"), { small: true, disabled: Boolean(busy) || !song, title: busy ? "A file is being sent." : song ? "Takes it off the film. Its file stays." : "No song file is attached.", onClick: () => attempt(() => set("")) })));
  }

  return { el, paint, take };
}
