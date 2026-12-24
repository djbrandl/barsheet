// barsheet: the line that says where the open thing belongs: World / Film / Scene / Shot (or Run, or Take). The shell knows
// the world and the film; a page says the rest (onPath).

import { h, clear } from "./ui.js";

let rest = [];

/** What stands after the film: [[words, href]...]; the last one is the open thing. */
export function onPath(crumbs) {
  rest = crumbs.filter(Boolean);
  window.dispatchEvent(new Event("path"));
}

/** Draw the line in `el`: the world and the film (`own`), then what the page said. */
export function crumbs(el, own) {
  const all = [...own, ...rest];
  const sig = JSON.stringify(all);
  if (el.dataset.sig === sig) return;
  el.dataset.sig = sig;
  clear(el);
  el.hidden = !all.length;
  all.forEach(([words, href], i) => {
    if (i) el.appendChild(h("span", { class: "sep", attrs: { "aria-hidden": "true" } }, "/"));
    el.appendChild(i === all.length - 1 || !href ? h("b", {}, words) : h("a", { href }, words));
  });
}
