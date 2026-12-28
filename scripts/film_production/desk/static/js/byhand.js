// barsheet: an H3 run made by hand in ComfyUI, from the run's bar. Two steps in one dialog: the run goes there as a workflow to
// change and run, and the video made with it comes back as the run's next take, picked from what ComfyUI saved or dropped in.

import { act } from "./icons.js";
import { h, add, clear, fmt, button, modal, spinner, attempt, refusalWords } from "./ui.js";
import { api } from "./api.js";
import { afterSave } from "./bar.js";
import { jobHref } from "./place.js";
import { dropBox } from "./views/assets.js";
import { titleOf } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** `came()`: a take was brought in, so the page reads itself again. */
export function openByHand(ctx, job, came) {
  const p = ctx.project;
  const put = h("div", { class: "bh-out", attrs: { role: "status" } });
  const list = h("div", { class: "bh-out" });
  const back = h("div", { class: "bh-out", attrs: { role: "status" } });
  let busy = false;
  let looking = 0;

  const wait = (box, words) => add(clear(box), h("div", { class: "muted small" }, spinner(), ` ${words}`));
  const failed = (box, e) => add(clear(box), h("div", { class: "red", attrs: { role: "alert" } }, refusalWords(e)));
  /** One thing at a time: `fn` with the presses held. */
  const once = async (box, words, fn) => {
    if (busy) return;
    busy = true;
    wait(box, words);
    try { await fn(); } catch (e) { failed(box, e); } finally { busy = false; }
  };

  const exportIt = () => once(put, "Putting it in ComfyUI...", async () => {
    const r = await api.comfyExport(p, job.id);
    add(clear(put),
      h("p", {}, "It is in ComfyUI, with its prompt, settings and ", r.pictures === 1 ? "picture" : `${r.pictures} pictures`, ". Nothing is running."),
      h("p", {}, "Open Workflows there, then ", [...r.folder, r.name].map((x, i) => [i ? " / " : "", h("b", {}, x)]), "."),
      h("p", { class: "small muted" }, "Not in the list yet? Press Refresh at the top of that list."));
  });

  async function look() {
    const mine = ++looking;
    let videos;
    try { videos = arr((await api.comfyFound(p, job.id)).videos); } catch (e) { return void (mine === looking && failed(list, e)); }
    if (mine !== looking) return;
    add(clear(list), videos.length ? videos.map((v) => h("div", { class: "bh-row" },
      h("div", {}, h("b", {}, v.name), h("div", { class: "small muted" }, `${fmt.datetime(new Date(v.at * 1000).toISOString())}, ${fmt.bytes(v.bytes)}`)),
      button(act("upload", "Bring it in"), { small: true, onClick: () => bring({ name: v.name }) })))
      : h("p", { class: "muted small" }, "Videos made with this take's workflow are listed here by themselves."));
  }

  const bring = (what) => once(back, "Bringing it in...", async () => {
    const body = what.file ? { file: (await api.uploadBeside(p, what.file)).file.path } : { name: what.name };
    const r = await api.comfyBring(p, { job: job.id, ...body });
    if (came) came();
    add(clear(back),
      h("div", { class: "bh-row" }, h("b", {}, `It is Version ${r.take} of this take.`), h("a", { class: "btn small primary", href: jobHref(ctx, job, r.take), on: { click: () => box.close() } }, `Watch Version ${r.take}`)),
      r.prompt ? [h("div", { class: "bh-row" }, h("span", {}, "You changed its prompt in ComfyUI. The take still has its own."), button(act("accept", "Use the changed prompt"), { small: true, onClick: (e) => useWords(r.prompt, e.currentTarget) })),
        h("details", {}, h("summary", { class: "small" }, "Read the changed prompt"), h("pre", { class: "as-prompt" }, r.prompt))] : null,
      r.known ? null : h("p", { class: "small muted" }, "The file does not say which prompt and settings made it, so the version cannot either."));
    look();
  });

  async function useWords(text, b) {
    b.disabled = true;
    const res = await attempt(() => api.set(p, { op: "text.new", scope: job.id, kind: "prompt", text }));
    if (!res) return void (b.disabled = false);
    afterSave(ctx, res, "Saved. The take has the changed prompt.");
    b.replaceWith(h("span", { class: "small muted" }, "The take has it now."));
    if (came) came();
  }

  const box = modal({
    title: `${titleOf(`job:${job.id}`)}, made in ComfyUI`,
    body: h("div", { class: "bh" },
      h("section", {}, h("h3", {}, "1. Change it and run it there"),
        h("p", { class: "muted" }, "ComfyUI gets a workflow that is set up exactly as this take is. Change what you like and press Run there."),
        h("div", {}, button(act("by_hand", "Put it in ComfyUI"), { kind: "primary", onClick: exportIt })), put),
      h("section", {}, h("h3", {}, "2. Bring the video back"),
        h("p", { class: "muted" }, "It becomes the take's next version, to watch and use like any other."), list,
        dropBox("video", (f) => { if (f) bring({ file: f }); }), back)),
    onClose: () => { looking = -1e9; window.removeEventListener("focus", look); },
  });
  wait(list, "Looking for videos...");
  look();
  window.addEventListener("focus", look); // the director comes back from ComfyUI
  return box;
}
