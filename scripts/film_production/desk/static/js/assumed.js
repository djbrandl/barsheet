// What a first draft assumed: the lines it marked [added] and the questions it left open, each with Accept and Strike.
// It stands on the Idea, the Script and a scene's beats, under the version in use, until nothing marked is left in it.

import { h, add, clear, button, toast } from "./ui.js";
import { titled } from "./icons.js";
import { runOp } from "./form.js";

const picks = new Map(); // "<project>/<scope>/<kind>/<seen>" -> Map(line -> "accept" | "strike"), kept while the page is open
const folded = new Set(); // the same keys, for a card the director folded
const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/**
 * The card, or null when nothing is left to settle. `items`: [{line, is, text, under}] of version `v`, whose words are
 * named by `seen`: text is all that a strike takes, under how many lines stand under it and stay. `onDone` after a save.
 */
export function assumedCard(ctx, { scope, kind, v, seen, items, what, onDone }) {
  if (!Array.isArray(items) || !items.length) return null;
  const key = `${ctx.project}/${scope}/${kind}/${seen}`;
  if (!picks.has(key)) picks.set(key, new Map());
  const picked = picks.get(key);
  const added = items.filter((x) => x.is === "added");
  const asked = items.filter((x) => x.is === "question");
  const out = h("div", { class: "fm-out" });
  const save = button("Save", { kind: "primary small", onClick: () => settle() });
  const said = h("span", { class: "small muted", attrs: { role: "status" } });
  let busy = false;

  function tell() {
    const n = picked.size;
    save.disabled = busy || !n;
    clear(said).textContent = !n ? "Pick Accept or Strike. What you leave stays marked."
      : `${n} of ${items.length} picked. ${kind === "beats" ? `Saving writes a new version; ${v} stays.` : `Saving changes ${v} itself.`}`;
  }

  function row(x) {
    const set = (to) => {
      if (picked.get(x.line) === to) picked.delete(x.line);
      else picked.set(x.line, to);
      paint();
      tell();
    };
    const pick = (to, label) => button(label, { small: true, onClick: () => set(to) });
    const yes = pick("accept", "Accept");
    const no = pick("strike", "Strike");
    const el = h("li", { class: "asm-row" },
      h("span", { class: "asm-text" }, x.text, x.under ? h("span", { class: "small faint" }, ` (what stands under it stays: ${count(x.under, "line", "lines")})`) : null),
      h("span", { class: "row asm-acts", attrs: { role: "group", "aria-label": x.text.slice(0, 80) } }, yes, no));
    const paint = () => {
      const now = picked.get(x.line);
      yes.setAttribute("aria-pressed", String(now === "accept"));
      no.setAttribute("aria-pressed", String(now === "strike"));
      el.classList.toggle("struck", now === "strike");
    };
    paint();
    return el;
  }

  async function settle() {
    if (busy || !picked.size) return;
    busy = true;
    tell();
    const of = (to) => [...picked].filter(([, x]) => x === to).map(([line]) => line);
    const res = await runOp(ctx.project, { op: "text.settle", scope, kind, v, base: seen, accept: of("accept"), strike: of("strike") }, { host: out });
    busy = false;
    tell();
    if (!res) return;
    picks.delete(key);
    toast(kind === "beats" ? `The new version of ${what} is the one in use.` : `${v} of ${what} is saved.`, "ok");
    await onDone();
  }

  const group = (title, hint, list) => (list.length ? [
    h("h4", { class: "asm-title" }, title, h("span", { class: "small muted" }, ` ${hint}`)),
    h("ul", { class: "asm-list" }, list.map(row))] : null);
  tell();
  const card = h("details", { class: "asm" },
    h("summary", {}, titled("What the draft assumed"), h("span", { class: "small muted" }, [added.length ? count(added.length, "added line", "added lines") : "", asked.length ? count(asked.length, "open question", "open questions") : ""].filter(Boolean).join(", "))),
    group("Added lines", "Accept keeps the line, Strike removes it and nothing else.", added),
    group("Open questions", "Accept leaves the question open in the text, Strike removes it.", asked),
    h("div", { class: "row wrap" }, save, said), out);
  card.open = !folded.has(key);
  card.addEventListener("toggle", () => (card.open ? folded.delete(key) : folded.add(key)));
  return card;
}
