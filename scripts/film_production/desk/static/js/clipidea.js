// barsheet: an idea from a reference clip (E40), one dialog opened from the Idea step and from a video in the library. The
// clip is one of the library's videos, or a file dropped here; Gemini reads it as a story (the ordinary review panel: the
// upload is the press that is asked for); Claude then writes a new version of the idea from that read, in the same go unless
// the box is cleared, or on a press when the clip was read before.

import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, modal, reader, spinner } from "./ui.js";
import { runPanel } from "./runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 3000;
const VIDEO = ".mp4,.mov,.webm,.mkv";

/** Gemini's newest read of a clip as a story that can be drafted from, or null. */
export function storyRead(reports) {
  return arr(reports).findLast((r) => r.by === "gemini" && r.brief === "arc" && r.verified && !r.stale) || null;
}

/** Why the newest story read of a clip cannot be written from: what it lacks, or "" when there is none. */
export function readTrouble(reports) {
  const last = arr(reports).findLast((r) => r.by === "gemini" && r.brief === "arc");
  if (!last || (last.verified && !last.stale)) return "";
  return last.stale ? "The clip changed since Gemini read it, so that read is of another clip. Have it read again."
    : "Gemini answered, but its answer does not show that it opened the clip, so nothing is written from it. Have it read again.";
}

/** The message that starts the draft turn. */
export const clipMessage = (film, id) => `Draft the routine story-from-reference for ${film} from library:${id}.`;

/** Open it; id: the library video to start with, or none to choose. */
export async function openClipIdea(ctx, id = null) {
  const { project, film } = ctx;
  const title = (arr(ctx.data && ctx.data.films).find((f) => f.id === film) || {}).title || film;
  const pick = h("select", { class: "select", attrs: { "aria-label": "The clip" } });
  const sent = h("div", { class: "fm-out" });
  const step = h("div", {});
  const why = h("div", { class: "small amber", attrs: { role: "status" } });
  const S = { id, videos: [], shown: "", panel: null, busy: false, read: null, unread: null };

  const start = () => ctx.discuss("project", "The world's conversation", { mode: "do", text: clipMessage(film, S.id), send: true }); // it closes this dialog
  const write = button("Write the idea", { kind: "primary", disabled: true, title: "Claude writes it in the world's conversation", onClick: () => { if (S.read) start(); } });
  const go = h("input", { type: "checkbox", checked: true });
  const onward = h("label", { class: "row" }, go, h("span", {}, "Write the idea as soon as Gemini has read the clip, while this stays open"));

  async function videos() {
    const m = await api.model(project);
    S.videos = arr(m && m.library).filter((e) => e.kind === "video" && !e.wanted);
    if (S.id && !S.videos.some((e) => e.id === S.id)) S.id = null;
    clear(pick);
    add(pick, h("option", { value: "" }, S.videos.length ? "Choose a video of the library" : "No video in the library yet"),
      S.videos.map((e) => h("option", { value: e.id }, [e.id, e.about || String(e.path || "").split("/").pop()].join(": "))));
    pick.value = S.id || "";
  }

  /** The second step: what Gemini read of the chosen clip, else the panel that has it read. */
  async function look() {
    const mine = S.id;
    let read = null;
    let trouble = "";
    if (mine) {
      try {
        const { reports } = await api.reviews(project, `library:${mine}`);
        read = storyRead(reports);
        trouble = read ? "" : readTrouble(reports);
      } catch (e) {
        if (mine === S.id && S.shown !== "error") { S.shown = "error"; add(clear(step), h("div", { class: "hint red" }, errorText(e))); }
        return;
      }
    }
    if (mine !== S.id || !m.el.isConnected) return;
    S.read = read;
    write.disabled = !read;
    onward.hidden = !mine || !!read;
    if (read && S.unread === mine && go.checked) return void start(); // read while this was open, and the box said so
    S.unread = mine && !read ? mine : null;
    const now = !mine ? "none" : read ? `${mine} ${read.id}` : `${mine} unread`;
    why.textContent = trouble;
    if (now === S.shown) return;
    S.shown = now;
    if (S.panel) S.panel.stop();
    S.panel = null;
    clear(step);
    if (!mine) return add(step, h("p", { class: "small muted" }, "Choose the clip first."));
    if (read) {
      return add(step, h("div", { class: "row wrap" },
        h("span", {}, `Gemini read it as a story${read.date ? `, ${fmt.datetime(read.date)}` : ""}.`),
        read.file && read.file.exists && read.file.text_url ? button("Read the report", { small: true, onClick: () => reader({ title: `${read.id}: ${read.path || ""}`, textUrl: read.file.text_url }) }) : null));
    }
    S.panel = runPanel(ctx, { kind: "review", item: `library:${mine}`, brief: "arc" });
    add(step, h("p", { class: "small muted" }, "This uploads the clip to Google; Gemini writes what happens in it, in order, with the turn, the shots and the ending."), S.panel.el);
  }

  async function take(file) {
    if (!file || S.busy) return;
    if (!VIDEO.split(",").some((x) => file.name.toLowerCase().endsWith(x))) return void add(clear(sent), h("div", { class: "hint red" }, `Only a video (${VIDEO.replaceAll(",", ", ")}).`));
    S.busy = true;
    const said = h("span", {}, `Adding ${file.name} to the library...`);
    add(clear(sent), h("div", { class: "small muted" }, spinner(), " ", said));
    try {
      const up = await api.upload(project, file, (x) => { said.textContent = `Adding ${file.name} to the library: ${Math.round(x * 100)}%`; });
      const res = await api.set(project, { op: "ref.add", file: up.file.path, tags: ["reference"], about: `Reference clip: ${file.name}` });
      const had = new Set(S.videos.map((e) => e.id));
      await videos();
      S.id = (S.videos.find((e) => !had.has(e.id)) || {}).id || S.id;
      pick.value = S.id || "";
      add(clear(sent), h("div", { class: "small muted" }, arr(res && res.lines)[0] || "Added to the library."));
      ctx.refreshProject().catch(() => {});
    } catch (e) {
      add(clear(sent), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
    }
    S.busy = false;
    await look();
  }

  const input = h("input", { type: "file", accept: VIDEO, class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" }, on: { change: () => { const f = input.files[0]; input.value = ""; take(f); } } });
  const drop = h("div", { class: "lib-drop as-drop", on: {
    dragenter: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
    dragover: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
    dragleave: () => drop.classList.remove("over"),
    drop: (ev) => { ev.preventDefault(); ev.stopPropagation(); drop.classList.remove("over"); take(ev.dataTransfer.files[0]); },
  } }, h("span", { class: "muted small" }, "or drop a video here"), button("Choose the file", { small: true, onClick: () => input.click() }), input);
  pick.addEventListener("change", () => { S.id = pick.value || null; look(); });

  try {
    await videos();
  } catch (e) {
    add(sent, h("div", { class: "hint red" }, errorText(e)));
  }
  const m = modal({
    title: `An idea for ${title} from a clip`, wide: true, onClose: () => { if (S.panel) S.panel.stop(); },
    body: [
      h("div", { class: "fm-sub" }, "1. The clip"), pick, drop, sent,
      h("div", { class: "fm-sub" }, "2. Gemini reads it as a story"), why, step, onward,
      h("div", { class: "fm-sub" }, "3. The idea"),
      h("p", { class: "small muted" }, `Claude writes a new version of the idea of ${title} from that read: what happens and when it turns stays, the people, the place and the details are the film's own. Every line says whether it is from the reference or added. The versions before it stay.`),
      h("div", { class: "row" }, write),
    ],
  });
  const tick = async () => {
    if (!m.el.isConnected) return;
    if (!document.hidden && !S.busy) await look();
    setTimeout(tick, LOOK_MS);
  };
  await look();
  setTimeout(tick, LOOK_MS);
}

/** The button that opens it. */
export const clipButton = (ctx, words, id = null) => button(words, { small: true, title: "Gemini reads the clip as a story, then Claude writes an idea from it: shows what is uploaded first", onClick: () => openClipIdea(ctx, id) });
