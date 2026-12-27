// barsheet: a choice from a list whose lines carry marks or pictures, which a browser's own dropdown cannot show. It opens and closes, and
// answers the keys, as that one does.

import { h, add, clear } from "./ui.js";
import { icon } from "./icons.js";
import { popover, closePopover } from "./popover.js";
import { versionMarks } from "./kinds.js";

/**
 * -> {el, value(), set(lines, value)}. lines: [{value, words, lead, note, mark, said, pic}] or {head, note} before the lines of a group. lead: said in bold
 * before the words; note: a little more, at the end; mark(): its mark, made anew for the list and for the press, and said: what that says; pic: a small picture's address.
 */
export function listPick(label, lines, value, onPick, { cls = "" } = {}) {
  const el = h("button", { class: `select model-pick lp ${cls}`.trim(), type: "button", attrs: { "aria-haspopup": "listbox" }, on: { click: open } });
  const inside = (x) => [x.pic ? h("img", { class: "lp-pic", src: x.pic, alt: "", loading: "lazy" }) : null,
    h("span", { class: "who-name truncate" }, x.lead ? [h("b", {}, x.lead), " "] : null, x.words), x.note ? h("span", { class: "lp-note" }, x.note) : null, x.mark ? x.mark() : null];
  function paint() {
    const x = lines.find((y) => y.value === value && !y.head) || { words: "" };
    const said = [x.lead, x.words, x.note, x.said].filter(Boolean).join(", ");
    el.setAttribute("aria-label", `${label}: ${said}`);
    el.title = said;
    add(clear(el), inside(x), icon("down"));
  }
  let list = null;
  function open() {
    if (list && list.isConnected) return closePopover();
    const rows = [];
    list = h("div", { class: "who-list lp-list", attrs: { role: "listbox", "aria-label": label } }, h("div", { class: "who-rows" }, lines.map((x) => {
      if (x.head) return h("div", { class: "lp-head", attrs: { role: "presentation" } }, h("span", { class: "truncate" }, x.head), x.note || null);
      const row = h("button", { class: `who-row${x.value === value ? " now" : ""}`, type: "button", title: x.words, attrs: { role: "option", "aria-label": [x.lead, x.words, x.note, x.said].filter(Boolean).join(", "), "aria-selected": String(x.value === value) }, on: { click: () => {
        closePopover();
        if (x.value === value) return;
        value = x.value;
        paint();
        onPick(value);
      } } }, inside(x));
      rows.push([row, `${x.lead || ""} ${x.words}`.trim().toLowerCase()]);
      return row;
    })));
    let typed = "";
    let at = 0;
    const go = (i) => { const [row] = rows[Math.min(rows.length - 1, Math.max(0, i))] || []; if (row) row.focus(); };
    const place = popover(el, list, { own: true, key: (e) => {
      const i = rows.findIndex(([row]) => row === document.activeElement);
      if (e.key === "ArrowDown") go(i + 1);
      else if (e.key === "ArrowUp") go(i - 1);
      else if (e.key === "Home") go(0);
      else if (e.key === "End") go(rows.length - 1);
      else if (e.key === "Tab") closePopover();
      else if (e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey) { // typing goes to the line that begins so
        typed = Date.now() - at > 800 ? e.key.toLowerCase() : typed + e.key.toLowerCase();
        at = Date.now();
        go(rows.findIndex(([, words]) => words.startsWith(typed)) >= 0 ? rows.findIndex(([, words]) => words.startsWith(typed)) : i);
      } else return false;
      return true;
    } });
    list.style.minWidth = `${Math.min(el.offsetWidth || 0, innerWidth - 16)}px`;
    place();
    go(Math.max(0, rows.findIndex(([row]) => row.classList.contains("now"))));
  }
  el.addEventListener("keydown", (e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); open(); } });
  paint();
  return { el, value: () => value, set: (more, v) => { lines = more; value = v; paint(); } };
}

/** The versions of one thing beside its name, in the order given. chosen: the one shown; current: the one in use; onPick(v) on a change. */
export const versionSelect = (versions, chosen, current, label, onPick) => listPick(label, versions.map((x) => ({
  value: x.v, words: String(x.v).replace(/^v(\d+)$/, "Version $1"), said: [x.v === current ? "in use" : "", x.mark || ""].filter(Boolean).join(", "), mark: () => versionMarks(x, x.v === current, false) })), chosen, onPick, { cls: "ver-select" }).el;
