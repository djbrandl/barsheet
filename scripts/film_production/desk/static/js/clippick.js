// barsheet: choosing a video of the library, or dropping one in: the first step of whatever starts from a clip (clipidea.js, cliplayout.js).

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, errorText, spinner } from "./ui.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const VIDEO = ".mp4,.mov,.webm,.mkv";

/** clipPick(ctx, {id, onPick}) -> {els: what goes on the page, load(): the library read, id(), busy()}. onPick(id | null): another one is chosen, or a dropped one is in the library. */
export function clipPick(ctx, { id = null, onPick }) {
  const { project } = ctx;
  const pick = h("select", { class: "select", attrs: { "aria-label": "The clip" } });
  const sent = h("div", { class: "fm-out" });
  const S = { id, videos: [], busy: false };

  async function videos() {
    const m = await api.model(project);
    S.videos = arr(m && m.library).filter((e) => e.kind === "video" && !e.to_make && !e.track);
    if (S.id && !S.videos.some((e) => e.id === S.id)) S.id = null;
    clear(pick);
    add(pick, h("option", { value: "" }, S.videos.length ? "Choose a video of the library" : "No video in the library yet"),
      S.videos.map((e) => h("option", { value: e.id }, [e.id, e.about || String(e.path || "").split("/").pop()].join(": "))));
    pick.value = S.id || "";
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
    await onPick(S.id);
  }

  const input = h("input", { type: "file", accept: VIDEO, class: "lib-hidden", attrs: { tabindex: "-1", "aria-hidden": "true" }, on: { change: () => { const f = input.files[0]; input.value = ""; take(f); } } });
  const drop = h("div", { class: "lib-drop as-drop", on: {
    dragenter: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
    dragover: (ev) => { ev.preventDefault(); drop.classList.add("over"); },
    dragleave: () => drop.classList.remove("over"),
    drop: (ev) => { ev.preventDefault(); ev.stopPropagation(); drop.classList.remove("over"); take(ev.dataTransfer.files[0]); },
  } }, h("span", { class: "muted small" }, "or drop a video here"), button(act("upload", "Choose the File"), { small: true, onClick: () => input.click() }), input);
  pick.addEventListener("change", () => { S.id = pick.value || null; onPick(S.id); });

  return {
    els: [pick, drop, sent], id: () => S.id, busy: () => S.busy,
    load: async () => { try { await videos(); } catch (e) { add(sent, h("div", { class: "hint red" }, errorText(e))); } },
  };
}
