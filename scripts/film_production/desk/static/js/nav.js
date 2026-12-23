// The step navigation's words and addresses, shared by every page.
// A film's address is #/p/<world>/f/<film>/<step>[/<item>]; #/p/<world> is the world page.

export const STEPS = ["idea", "script", "storyboard", "assets", "shots", "pick", "cut"];

export const STEP_LABELS = {
  film: "Film", idea: "Idea", script: "Script", storyboard: "Storyboard",
  assets: "Assets", shots: "Shots", pick: "Pick", cut: "Cut",
};

export function stepHref(world, film, step, item) {
  const w = `#/p/${encodeURIComponent(world)}`;
  if (!film) return w;
  let h = `${w}/f/${encodeURIComponent(film)}`;
  const hasItem = item != null && item !== "";
  // The strip home is the bare film address; a strip selection is film/<item>.
  if (step && (step !== "film" || hasItem)) {
    h += `/${step}`;
    if (hasItem) h += `/${encodeURIComponent(item)}`;
  }
  return h;
}

/** The world's spend: the Spend section of its page. */
export const spendHref = (world) => `${stepHref(world)}/spend`;

/** The world's default model per step: the Who answers section of its page. */
export const modelsHref = (world) => `${stepHref(world)}/models`;

/** Where "a render is going" leads: a still to Pictures (of the first film when none is open), a take to Shots. */
export function runningHref(world, film, films, still) {
  const at = film || (still && Array.isArray(films) && films.length ? films[0].id : null);
  if (!at) return stepHref(world, null);
  return still ? stepHref(world, at, "assets", "pictures") : stepHref(world, at, "shots");
}

export const QUEUE_HREF = "#/runs";

export function filmQuery(film) {
  return film ? `?film=${encodeURIComponent(film)}` : "";
}
