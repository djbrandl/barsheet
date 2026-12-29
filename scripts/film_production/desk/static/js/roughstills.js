// barsheet: the press that makes a quick picture of every shot of a film that has none ("Generate Rough Stills").
//
//   roughStillsPress(ctx, film) -> {label, onClick, disabled, title} | null
//
// ctx: a view's context, with the project read in ctx.data. film: a film's id. null: the film has no shot without a picture of any kind, so there
// is nothing to press for. disabled, with the reason as its title: nothing is written yet about any of those shots.
// The press opens the run's dialog (runs.js), which says how many pictures and about how long before Start. All the rest is the server's
// (rough_stills.py, wanted_run.py --rough): each picture is attached to its shot by the run, whatever page is open or none.

import { act } from "./icons.js";
import { toast } from "./ui.js";
import { openRun } from "./runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const many = (n) => (n === 1 ? "the 1 shot" : `the ${n} shots`);

export function roughStillsPress(ctx, film) {
  const { shots = 0, make = 0 } = (arr(ctx.data && ctx.data.films).find((f) => f.id === film) || {}).bare || {};
  if (!shots) return null;
  const label = act("generate_all", "Generate Rough Stills");
  const again = () => ctx.refreshAll().catch(() => {});
  return { label, disabled: !make,
    title: make ? `Makes a quick picture, half size and from the words alone, of ${many(make)} without one, on this PC, one after another. How long it takes is shown first. A stop keeps what is made.`
      : "Nothing is written yet about the shots that have no picture.",
    onClick: () => openRun(ctx, { kind: "still", item: "rough", press: true, film, title: label.words, told: (run) => { toast(run.outcome, "ok"); again(); }, closed: again }) };
}
