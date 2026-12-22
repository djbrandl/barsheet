// What a card of picks saved together needs, whatever its rows look like: the picks, kept while the page is open; one Save
// with a line beside it; no second press while one is on its way. For assumed.js (Accept and Strike) and sessions.js (ticks).

import { h, clear, button } from "./ui.js";

const picks = new Map(); // key -> Map(id -> "accept" | "strike")

/**
 * {picked, paints, paint, out, foot}. `key` names exactly the things on the card, so a pick never lands on others. A row
 * pushes to `paints` what shows its own pick, and calls paint() after a change of `picked`; the card calls it once when it
 * is built. `tell()`: the line beside Save. `none`: Save works with nothing picked. `save(out)`: true once it is saved.
 */
export function pickCard({ key, tell, save, none = false }) {
  if (!picks.has(key)) picks.set(key, new Map());
  const picked = picks.get(key);
  const paints = [];
  const out = h("div", { class: "fm-out" });
  const said = h("span", { class: "small muted", attrs: { role: "status" } });
  let busy = false;
  const go = button("Save", { kind: "primary small", onClick: async () => {
    if (busy) return;
    busy = true;
    paint();
    const done = await save(out);
    busy = false;
    if (done) picks.delete(key);
    paint();
  } });
  function paint() {
    for (const one of paints) one();
    go.disabled = busy || !(none || picked.size);
    clear(said).textContent = tell();
  }
  return { picked, paints, paint, foot: [h("div", { class: "row wrap" }, go, said), out] };
}
