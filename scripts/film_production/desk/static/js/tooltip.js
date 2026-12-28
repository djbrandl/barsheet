// barsheet: what a press or a mark says of itself. One box for the whole desk in place of the browser's own: it opens when the
// pointer rests on a thing for a third of a second, and at once when the keyboard's focus comes to it; it is never pressed and it
// never holds the focus. A thing still says its words with `title`, as everywhere in the desk: they are moved to data-tip the
// moment the thing is met, so the browser shows no second box, and a reader of the screen is told them as before.

const WAIT = 350; // ms the pointer rests before the box opens
const WARM = 400; // ms after a box closed in which the next one opens at once

let box = null;
let on = null; // the thing the open box is of
let timer = 0;
let shutAt = 0;

/** The words of a thing, taken from its title. A press that is off keeps the browser's own box: it hears no pointer. */
function take(el) {
  if (!el.hasAttribute("title") || el.disabled) return;
  const said = el.getAttribute("title").trim();
  el.removeAttribute("title");
  if (!said) return void delete el.dataset.tip;
  el.dataset.tip = said;
  const name = (el.getAttribute("aria-label") || el.textContent || "").trim();
  if (!name && !el.hasAttribute("aria-labelledby")) el.setAttribute("aria-label", said);
  else if (name !== said) el.setAttribute("aria-description", said);
}

function thing(node) {
  const el = node && node.closest ? node.closest("[title], [data-tip]") : null;
  if (!el) return null;
  take(el);
  const said = el.dataset.tip;
  return said && said !== (el.textContent || "").trim() ? el : null; // words that already stand on it are not said twice
}

function place(el) {
  const at = el.getBoundingClientRect();
  const mine = box.getBoundingClientRect();
  const gap = 6;
  const under = at.bottom + gap + mine.height <= innerHeight - 8 || at.top - gap - mine.height < 8;
  const left = Math.min(Math.max(8, at.left + at.width / 2 - mine.width / 2), Math.max(8, innerWidth - mine.width - 8));
  box.style.left = `${Math.round(left)}px`;
  box.style.top = `${Math.round(under ? at.bottom + gap : at.top - gap - mine.height)}px`;
}

function open(el) {
  clearTimeout(timer);
  if (!el.isConnected || !el.dataset.tip) return;
  if (!box) {
    box = document.createElement("div");
    box.className = "hint-box";
    box.setAttribute("role", "tooltip");
    document.body.appendChild(box);
  }
  on = el;
  box.textContent = el.dataset.tip;
  box.hidden = false;
  place(el);
}

function shut() {
  clearTimeout(timer);
  if (box && !box.hidden) {
    box.hidden = true;
    shutAt = Date.now();
  }
  on = null;
}

/** Start it once, for the whole desk. */
export function startTooltips() {
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType === "touch") return;
    const el = thing(e.target);
    if (el === on) return;
    shut();
    if (!el) return;
    if (Date.now() - shutAt < WARM) open(el);
    else timer = setTimeout(() => open(el), WAIT);
  });
  document.addEventListener("pointerout", (e) => {
    const to = e.relatedTarget;
    const of = on || thing(e.target);
    if (of && to && of.contains(to)) return;
    shut();
  });
  document.addEventListener("focusin", (e) => {
    const el = thing(e.target);
    if (el && el.matches(":focus-visible")) open(el);
  });
  document.addEventListener("focusout", shut);
  document.addEventListener("pointerdown", shut, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") shut(); }, true);
  document.addEventListener("scroll", shut, true);
  addEventListener("hashchange", shut);
  addEventListener("blur", shut);
}
