// barsheet: the director's own video as a take of a run, whatever model the run is for. One drop box and, if it cost anything,
// what it cost; the file is copied into the world and is the run's next take, to watch and pick like any other.

import { h, add, clear, button, modal, spinner, refusalWords } from "./ui.js";
import { api } from "./api.js";
import { jobHref } from "./views/shots.js";
import { dropBox } from "./views/assets.js";
import { titleOf } from "./names.js";

/** {el, choose()}. `came()`: a video was brought in; `go()`: the director goes to watch it. */
export function ownVideo(ctx, job, came, go) {
  const p = ctx.project;
  const cost = h("input", { class: "input narrow", type: "number", min: "0", step: "any", placeholder: "0", dataset: { asks: "" }, id: `own-cost-${job.id}` });
  const out = h("div", { class: "bh-out", attrs: { role: "status" } });
  let busy = false;
  const take = async (file) => {
    if (!file || busy) return;
    const usd = cost.value.trim() === "" ? null : Number(cost.value);
    if (usd !== null && !(usd >= 0)) return void add(clear(out), h("div", { class: "red", attrs: { role: "alert" } }, "What it cost is a number of dollars, or empty."));
    busy = true;
    add(clear(out), h("div", { class: "muted small" }, spinner(), " Bringing it in..."));
    try {
      const path = (await api.uploadBeside(p, file)).file.path;
      const r = await api.ownBring(p, { job: job.id, file: path, ...(usd ? { usd } : {}) });
      cost.value = "";
      add(clear(out), h("div", { class: "bh-row" }, h("b", {}, `It is Take ${r.take} of this run.`), h("a", { class: "btn small primary", href: jobHref(ctx, "pick", job, r.take), on: { click: () => go && go() } }, `Watch Take ${r.take}`)));
      if (came) came();
    } catch (e) {
      add(clear(out), h("div", { class: "red", attrs: { role: "alert" } }, refusalWords(e)));
    } finally {
      busy = false;
    }
  };
  const drop = dropBox("video", take);
  return {
    el: h("div", { class: "own-video" }, drop, h("label", { class: "own-cost small muted" }, "What it cost, if anything: $", cost), out),
    choose: () => drop.querySelector("input[type=file]").click(),
  };
}

export function openOwnVideo(ctx, job, came) {
  const box = modal({
    title: `Your own video for ${titleOf(`job:${job.id}`)}`,
    body: h("div", { class: "bh" }, h("p", { class: "muted" }, "Made anywhere: another site, another program, a camera. It becomes this run's next take, to watch and pick like any other."),
      ownVideo(ctx, job, came, () => box.close()).el),
  });
  box.el?.querySelector(".own-video .btn")?.focus();
  return box;
}
