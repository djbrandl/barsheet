// barsheet: an idea from a reference clip (E40), one dialog opened from the Idea step and from a video in the library. The
// clip is one of the library's videos, or a file dropped here; Gemini reads it as a story (the ordinary review panel: its
// press is what uploads); Claude then writes a new version of the idea from that read, in the same go unless the box is
// cleared, or on a press when the clip was read before. Closed while Gemini reads, it goes on: `carry` waits for the read, and
// the Idea step says where it stands (`clipLine`) until a version written from the clip is there.

import { whoSelect } from "./whopick.js";
import { act, sign, byAi } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, modal, reader, spinner, toast } from "./ui.js";
import { stepHref } from "./nav.js";
import { reviewPanel } from "./reviewpanel.js";
import { ai, pressed, chosenNow, whoOf } from "./models.js";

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
  return last.stale ? "The clip's file changed since Gemini read it. Have it read again."
    : "Gemini answered, but nothing in its answer shows that it opened the clip, so no idea is written from it. Have it read again.";
}

const titleOf = (ctx) => (arr(ctx.data && ctx.data.films).find((f) => f.id === ctx.film) || {}).title || ctx.film;

/** The message that starts the draft turn (server.py CLIP_DRAFT reads it). */
export const clipMessage = (title, film, id) => `Write a new idea for ${String(title).replace(/\s+/g, " ").slice(0, 200)} (${film}) from the clip ${id}, the way Gemini read it.`;

// ----------------------------------------------------------------------------- an idea on its way
// {id: the clip, at, auto: whether Claude writes it by itself, asked: when Claude was
// asked, failed: why there is no read}, one per film, in this browser: a page loaded again still says where it stands.
const slot = (project, film) => `barsheet.clip.${project}/${film}`;
export function onItsWay(project, film) {
  try { return JSON.parse(localStorage.getItem(slot(project, film)) || "null"); } catch { return null; }
}
const lines = new Set(); // the Idea step's lines on screen, painted again when it changes
function keep(project, film, w) {
  try {
    if (w) localStorage.setItem(slot(project, film), JSON.stringify(w));
    else localStorage.removeItem(slot(project, film));
  } catch { /* no storage: the page then says nothing after a reload */ }
  for (const paint of lines) paint();
}

/** Ask Claude for the idea, in the world's conversation: whether it went. What only stands in the box was not asked. */
function ask(ctx, title, film, id) {
  const at = new Date().toISOString();
  const went = !!ctx.discuss("project", "The world's conversation", { mode: "do", text: clipMessage(title, film, id), send: true });
  keep(ctx.project, film, went ? { id, at, asked: at } : { id, at });
  return went;
}

/** The idea that is on its way from this clip and not asked for yet, or null. */
const pending = (project, film, id) => { const w = onItsWay(project, film); return w && w.id === id && !w.asked && !w.failed ? w : null; };

const carried = new Set(); // the ones this page waits for now
/** Wait for the read after the dialog is closed; then ask Claude, where the box said so and the world is still open. */
async function carry(ctx, title, film, w) {
  const { project } = ctx;
  const me = slot(project, film);
  keep(project, film, w);
  if (carried.has(me)) return;
  carried.add(me);
  let gone = 0;
  while (true) {
    await new Promise((r) => { setTimeout(r, LOOK_MS); });
    let now = onItsWay(project, film);
    if (!now || now.asked || now.failed) break;
    let reports;
    let run;
    try {
      ({ reports } = await api.reviews(project, `library:${now.id}`));
      run = ((await api.run(project)).review || {}).run;
    } catch { continue; }
    const then = onItsWay(project, film);
    if (!then || then.asked || then.id !== now.id) { if (then && !then.asked) continue; break; } // asked, or left, on the page meanwhile
    now = then; // the box of a dialog opened again can have been changed
    const read = storyRead(reports);
    if (read) {
      const open = location.hash === stepHref(project) || location.hash.startsWith(`${stepHref(project)}/`);
      if (now.auto && open) {
        toast(pressed(now.who, () => (ask(ctx, title, film, now.id) ? `Gemini has read the clip. ${ai()} now writes the idea of ${title}.`
          : `Gemini has read the clip for ${title}. The message to ${ai()} did not go: it waits in the conversation's box.`)));
      } else toast(`Gemini has read the clip for ${title}. No idea is written yet: the Idea step has the button.`);
      break;
    }
    const mine = run && run.key === `library:${now.id}` && run.brief === "arc";
    if (mine && run.state === "running") { gone = 0; continue; }
    if (++gone < 3) continue; // its end and its report may come a look apart
    const failed = readTrouble(reports) || (mine && run.state !== "done" && run.outcome) || "Gemini left no read of the clip.";
    keep(project, film, { ...now, failed });
    toast(`No idea was written for ${title}. ${failed}`, "error");
    break;
  }
  carried.delete(me);
}

/** The Idea step's line on an idea that comes from a clip: {el}; empty when none is on its way. versions: the idea's. */
export function clipLine(ctx, versions) {
  const { project, film } = ctx;
  const title = titleOf(ctx);
  const el = h("div", {});
  let sig = null;
  const paint = async () => {
    let w = onItsWay(project, film);
    if (w && arr(versions).some((v) => v.date > w.at && String(v.note || "").includes(w.id))) { keep(project, film, null); w = null; }
    let read = null;
    if (w && !w.asked && !w.failed) {
      try { read = storyRead((await api.reviews(project, `library:${w.id}`)).reports); } catch { return; }
    }
    const by = !!w && w.auto && carried.has(slot(project, film)); // asked by itself once it is read
    if (by) read = null;
    const waits = w && !w.asked && !w.failed && !read;
    const now = JSON.stringify([w, !!read]);
    if (now !== sig) {
      sig = now;
      clear(el);
      if (w) {
        const go = (words) => button(byAi(act("write_ai", words)), { small: true, kind: "primary", onClick: () => ask(ctx, title, film, w.id) });
        add(el, h("div", { class: "row wrap small", attrs: { role: "status" } },
          h("span", {}, waits ? `Gemini is reading the clip ${w.id}. ${by ? `${typeof w.who === "string" ? whoOf(w.who) : ai()} writes the idea when it has.` : "The idea is not written by itself; the button comes here."}`
            : w.failed ? `No idea was written from the clip ${w.id}. ${w.failed}`
              : w.asked ? `An idea was asked for from the clip ${w.id}, ${fmt.datetime(w.asked)}. It appears here as a new version.`
                : `Gemini has read the clip ${w.id}. No idea is written from it yet.`),
          read ? go("Write the Idea") : w.asked ? button(byAi(act("refresh", "Ask Again")), { small: true, onClick: () => ask(ctx, title, film, w.id) }) : null,
          w.failed ? button(act("watch", "Open the Clip"), { small: true, onClick: () => openClipIdea(ctx, w.id) }) : null,
          button(act("dismiss", "Leave It"), { small: true, kind: "ghost", onClick: () => keep(project, film, null) })));
      }
    }
  };
  const tick = async () => {
    if (!el.isConnected) return void lines.delete(paint);
    lines.add(paint);
    if (!document.hidden) await paint();
    setTimeout(tick, LOOK_MS);
  };
  setTimeout(tick, 50); // once it is on the page
  return el;
}

/** Open it; id: the library video to start with, or none to choose. */
export async function openClipIdea(ctx, id = null) {
  const { project, film } = ctx;
  const title = titleOf(ctx);
  const pick = h("select", { class: "select", attrs: { "aria-label": "The clip" } });
  const sent = h("div", { class: "fm-out" });
  const step = h("div", {});
  const why = h("div", { class: "small warn", attrs: { role: "status" } });
  const S = { id, videos: [], shown: "", panel: null, busy: false, read: null, unread: null };

  const start = () => { if (S.panel) S.panel.stop(); S.panel = null; ask(ctx, title, film, S.id); }; // it closes this dialog
  const write = button(byAi(act("write", "Write the Idea")), { kind: "primary", disabled: true, title: "Choose the clip first.", onClick: () => { if (S.read) start(); } });
  const opened = new Date().toISOString();
  // the box is the one that counts, also for a read that went on after an earlier close
  const go = h("input", { type: "checkbox", checked: true, on: { change: () => { const w = pending(project, film, S.id); if (w) keep(project, film, { ...w, auto: go.checked }); } } });
  const by = whoSelect((who) => { const w = pending(project, film, S.id); if (w) keep(project, film, { ...w, who }); });
  const chosen = () => (by.value() !== null ? by.value() : chosenNow());
  const boxAsKept = () => { const w = pending(project, film, S.id); if (w) { go.checked = !!w.auto; by.set(w.who); } };
  const onward = h("div", { class: "row wrap" }, h("label", { class: "row" }, go, h("span", {}, "Have")), by.el, h("span", {}, "write the idea as soon as Gemini has read the clip"));

  async function videos() {
    const m = await api.model(project);
    S.videos = arr(m && m.library).filter((e) => e.kind === "video" && !e.to_make);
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
    write.title = read ? `${ai()} writes it in the world's conversation` : mine ? "Gemini has not read the clip yet." : "Choose the clip first.";
    onward.hidden = !mine || !!read;
    const w = onItsWay(project, film);
    const elsewhere = !!w && w.id === mine && w.asked > opened; // another tab asked already
    if (read && S.unread === mine && go.checked && !elsewhere) return void start(); // read while this was open, and the box said so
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
        read.file && read.file.exists && read.file.text_url ? button(act("open", "Read the Report"), { small: true, onClick: () => reader({ title: "Gemini's report", textUrl: read.file.text_url }) }) : null));
    }
    S.panel = reviewPanel(ctx, { item: `library:${mine}`, brief: "arc", label: `the clip ${mine}` });
    add(step, S.panel.el);
  }

  async function take(file) {
    if (!file || S.busy) return;
    if (!VIDEO.split(",").some((x) => file.name.toLowerCase().endsWith(x))) return void add(clear(sent), h("div", { class: "hint red" }, `Only a video (${VIDEO.replaceAll(",", ", ")}).`));
    S.busy = true;
    const said = h("span", {}, `Adding ${file.name} to the library...`);
    add(clear(sent), h("div", { class: "small muted" }, spinner(), " ", said));
    try {
      const up = await api.upload(project, file, (x) => { said.textContent = `Adding ${file.name} to the library: ${Math.round(x * 100)}%`; });
      await api.set(project, { op: "ref.add", file: up.file.path, tags: ["reference"], about: `Reference clip: ${file.name}` });
      const had = new Set(S.videos.map((e) => e.id));
      await videos();
      S.id = (S.videos.find((e) => !had.has(e.id)) || {}).id || S.id;
      pick.value = S.id || "";
      add(clear(sent), h("div", { class: "small muted" }, `${file.name} is in the library now${S.id ? `, as ${S.id}` : ""}.`));
      ctx.refreshAll().catch(() => {});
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
  } }, h("span", { class: "muted small" }, "or drop a video here"), button(act("upload", "Choose the File"), { small: true, onClick: () => input.click() }), input);
  pick.addEventListener("change", () => { S.id = pick.value || null; boxAsKept(); look(); });

  try {
    await videos();
  } catch (e) {
    add(sent, h("div", { class: "hint red" }, errorText(e)));
  }
  boxAsKept();
  const m = modal({
    title: `An idea for ${title} from a clip`, wide: true,
    onClose: () => {
      if (S.panel && S.panel.going()) carry(ctx, title, film, { id: S.id, at: new Date().toISOString(), auto: go.checked, who: chosen() });
      if (S.panel) S.panel.stop();
    },
    body: [
      h("div", { class: "fm-sub" }, "1. The clip"), pick, drop, sent,
      h("div", { class: "fm-sub" }, "2. Gemini reads it as a story"), why, step, onward,
      h("div", { class: "fm-sub" }, "3. The idea"),
      h("p", { class: "small muted" }, `${ai()} writes a new version of the idea of ${title}. It keeps what happens in the clip and when the story turns; the people, the place and the details come from your film. Each line says whether it is from the clip or added. Earlier versions stay.`),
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

export const clipItem = (ctx, words, id = null) => [sign("upload", words), () => openClipIdea(ctx, id)];
