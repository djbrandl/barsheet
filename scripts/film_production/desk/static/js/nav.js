// The step navigation's words and addresses, shared by every page.
// A film's address is #/p/<world>/f/<film>/<step>[/<item>]; #/p/<world> is the world page.

import { PAGES, PAGE_STEP, MODES, PAGE_IN_MODE } from "./schema.js";

/** {step: its name}, the film's own page first: the model's (schema.js). */
export const STEP_LABELS = PAGES;
export const FILM_PAGES = Object.keys(PAGES).slice(1);
export const STEPS = FILM_PAGES.filter((k) => !PAGE_STEP[k]);
/** The step a page is of: its own, but for a page that is none. */
export const pageStep = (page) => PAGE_STEP[page] || page;
/** {page: its name in the row under its mode}. */
export const PAGE_LABELS = { ...PAGES, ...PAGE_IN_MODE };

/** The top menu's groups of pages for the open page (`tab`, "" for the film's own): {key, label, pages, current, go}. `go` is the page a
 *  press on the mode opens: the one of it last open (`last`, {mode: page}), else its first. */
export function modesFor(tab, last = {}) {
  return MODES.map((m) => ({ ...m, current: m.pages.includes(tab || "film"), go: m.pages.includes(last[m.key]) ? last[m.key] : m.pages[0] }));
}

export function stepHref(world, film, step, item) {
  const w = `#/p/${encodeURIComponent(world)}`;
  if (!film) return w;
  let h = `${w}/f/${encodeURIComponent(film)}`;
  const hasItem = item != null && item !== "";
  if (step && step !== "film") { // the bare address is the film's own page, the Bar Sheet
    h += `/${step}`;
    if (hasItem) h += `/${encodeURIComponent(item)}`;
  }
  return h;
}

/** Asked at a press that saves and then opens a page: stayed() says, once it is saved, whether the director is still where they pressed.
 *  Who went elsewhere meanwhile is not taken from there. */
export function stayer() {
  const at = location.hash;
  return () => location.hash === at;
}

/** The page of one piece of a film by its key: a job on Shoot, a scene on Storyboard. */
export const pieceHref = (world, film, key) => stepHref(world, film, String(key).startsWith("job:") ? "shoot" : "storyboard", String(key).slice(String(key).indexOf(":") + 1));

/** The world's spend: the Spend section of its page. */
export const spendHref = (world) => `${stepHref(world)}/spend`;

/** The world's default model per step: Who writes each step, on its page. */
export const modelsHref = (world) => `${stepHref(world)}/models`;

/** Where "a render is going" leads: a still to Pictures (of the first film when none is open), a take to Shoot. */
export function runningHref(world, film, films, still) {
  const at = film || (still && Array.isArray(films) && films.length ? films[0].id : null);
  if (!at) return stepHref(world, null);
  return still ? stepHref(world, at, "assets", "pictures") : stepHref(world, at, "shoot");
}

export const QUEUE_HREF = "#/runs";

export function filmQuery(film) {
  return film ? `?film=${encodeURIComponent(film)}` : "";
}

/** The page where a need of the server's (core/standing.py) is met. */
export function needHref(project, film, n) {
  const at = (step, item) => stepHref(project, film, step, item);
  const id = n.key.slice(n.key.indexOf(":") + 1);
  switch (n.act) {
    case "watch": { const [job, take] = id.split("/"); return `${at("shoot", job)}/${take}`; }
    case "write": return n.rung === "story" ? at("idea") : n.rung === "script" ? at("script") : n.rung === "prompt" ? at("shoot", id) : at("storyboard", n.scene);
    case "add": return n.rung === "prompt" ? at("shoot", `scene:${n.scene}`) : at("storyboard", n.scene);
    case "make": return n.rung === "blockout" ? at("blockout", n.scene) : n.rung === "stills" ? at("storyboard", n.scene) : at("assets", `rung:${n.scene}/${n.rung}`);
    case "picture": return at("assets", n.key.replace(/^location:/, "place:"));
    case "voice": return at("assets", `voice:${id}`);
    case "finish": return at("cut");
    default: return at("shoot", id); // look, fetch, start: a run
  }
}
