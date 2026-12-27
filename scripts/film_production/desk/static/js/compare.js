// Two versions of a text side by side with the changed lines marked: read only. Opened from More on the idea, the
// script and the song brief, and from the version menu of a scene's beats and plan and of a job's prompt. textRows is also what an undo shows.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, modal, spinner, errorText } from "./ui.js";
import { versionSelect } from "./picker.js";

const NEAR = 2; // unchanged lines left on each side of a change; a longer run is folded
const SIGN = { same: "", changed: "~", added: "+", removed: "−" };
const WORD = { changed: "changed", added: "added", removed: "removed" };

function cell(side, is) {
  if (!side) return h("div", { class: "cmp-cell none" });
  return h("div", { class: `cmp-cell ${is}` },
    h("span", { class: "cmp-n", attrs: { "aria-hidden": "true" } }, String(side.n)),
    h("span", { class: "cmp-text" }, side.text.map(([words, marked]) => (marked ? h("mark", {}, words) : words))));
}

const line = (r) => h("div", { class: "cmp-row" },
  cell(r.a, r.is === "added" ? "same" : r.is),
  h("span", { class: "cmp-sign", attrs: WORD[r.is] ? { "aria-label": WORD[r.is] } : { "aria-hidden": "true" } }, SIGN[r.is]),
  cell(r.b, r.is === "removed" ? "same" : r.is));

/** The rows of a comparison ({is, a, b}): a long run of unchanged lines is one button that opens it. */
export function textRows(rows) {
  const box = h("div", { class: "cmp" });
  for (let i = 0; i < rows.length;) {
    let j = i;
    while (j < rows.length && rows[j].is === "same") j += 1;
    const head = i === 0 ? 0 : NEAR; // nothing changed above the first run, nor below the last
    const tail = j === rows.length ? 0 : NEAR;
    if (j - i - head - tail > 2) {
      const hidden = rows.slice(i + head, j - tail);
      add(box, rows.slice(i, i + head).map(line));
      const fold = h("button", { type: "button", class: "cmp-fold" }, `${hidden.length} unchanged lines`);
      fold.addEventListener("click", () => fold.replaceWith(...hidden.map(line)));
      add(box, fold, rows.slice(j - tail, j).map(line));
    } else add(box, rows.slice(i, j).map(line));
    if (j < rows.length) add(box, line(rows[j]));
    i = j + 1;
  }
  return box;
}

/** The entry that opens the comparison, or null while there are fewer than two versions. `v`: the one on screen. */
export function compareItem(ctx, { scope, kind, what, count, v = null }) {
  return count > 1 ? [act("compare", "Compare versions"), () => openCompare(ctx.project, { scope, kind, what, v })] : null;
}

function openCompare(project, { scope, kind, what, v }) {
  const head = h("div", { class: "cmp-head" });
  const body = h("div", {});
  let seq = 0;
  let closed = false;
  modal({ title: `Compare versions of ${what}`, wide: true, body: [head, body], onClose: () => { closed = true; } });

  async function show(a, b, from = null) {
    const mine = ++seq;
    if (!head.firstChild) add(clear(body), h("div", { class: "muted small" }, spinner(), " Reading..."));
    let d;
    try {
      d = await api.compare(project, { scope, kind, a, b });
    } catch (e) {
      if (!closed && mine === seq) add(clear(body), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
      return;
    }
    if (closed || mine !== seq) return;
    const newest = [...d.versions].reverse();
    const pick = (side, label) => versionSelect(newest.map((x) => ({ ...x })), d[side].v, d.current, label,
      (chosen) => (side === "a" ? show(chosen, chosen === d.b.v ? d.a.v : d.b.v, "a") : show(chosen === d.a.v ? d.b.v : d.a.v, chosen, "b")));
    const left = pick("a", "Left version");
    const right = pick("b", "Right version");
    add(clear(head), left, right);
    if (from) (from === "a" ? left : right).focus();
    const missing = [d.a, d.b].filter((x) => x.error);
    const changed = d.rows.filter((r) => r.is !== "same").length;
    add(clear(body),
      missing.map((x) => h("p", { class: "small red" }, `${x.v} cannot be shown: ${x.error}.`)),
      missing.length ? null : h("p", { class: "small muted", attrs: { role: "status" } }, changed
        ? `${changed} ${changed === 1 ? "line differs" : "lines differ"} between ${d.a.v} and ${d.b.v}.`
        : `${d.a.v} and ${d.b.v} hold the same words.`),
      missing.length || !changed ? null : textRows(d.rows));
  }
  show(v, null);
}
