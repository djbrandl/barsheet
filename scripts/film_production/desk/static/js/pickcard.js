// What a card of picks saved together needs, whatever its rows look like: the picks, kept while the page is open; one Save
// with a line beside it; no second press while one is on its way. For sessions.js (ticks).

import { act } from "./icons.js";
import { h, clear, button } from "./ui.js";

const picks = new Map(); // key -> Map(id -> "accept" | "strike")

/**
 * {picked, paints, paint, press, foot}. `key` names exactly the things on the card, so a pick never lands on others. A row
 * pushes to `paints` what shows its own pick, and calls paint() after a change of `picked`; the card calls it once when it
 * is built. `tell()`: the line beside Save. `none`: Save works with nothing picked. `more`: another button after Save, which
 * may call press(), what Save does. `save(out)`: true once it is saved.
 */
export function pickCard({ key, tell, save, none = false, more = null }) {
  if (!picks.has(key)) picks.set(key, new Map());
  const picked = picks.get(key);
  const paints = [];
  const out = h("div", { class: "fm-out" });
  const said = h("span", { class: "small muted", attrs: { role: "status" } });
  let busy = false;
  const press = async () => {
    if (busy) return;
    busy = true;
    paint();
    const done = await save(out);
    busy = false;
    if (done) picks.delete(key);
    paint();
  };
  const go = button(act("save"), { kind: "primary small", onClick: press });
  function paint() {
    for (const one of paints) one();
    go.disabled = busy || !(none || picked.size);
    clear(said).textContent = tell();
  }
  return { picked, paints, paint, press, foot: [h("div", { class: "row wrap" }, go, more, said), out] };
}
