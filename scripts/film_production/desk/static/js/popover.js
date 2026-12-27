// barsheet: a list that opens at a press and stands over the page: one at a time, beside its press, closed by a press outside it, by
// Escape, or when the page changes. The menu of models (whopick.js) and every list of things (picker.js) stand in one.

let shut = null; // closes the open one

export const closePopover = () => { if (shut) shut(); };

/**
 * Put `el` at the press `at`. key(e): a key while it is open; true when it was taken. escape(): what Escape does, when not to close it.
 * own: a press on `at` itself is left to it, to close with. -> place(): call it when `el` changed its size.
 */
export function popover(at, el, { key, escape = closePopover, own = false } = {}) {
  closePopover();
  const box = at.getBoundingClientRect(); // before it is on the page: the menu it stands in may close
  const up = box.top > innerHeight - box.bottom && innerHeight - box.bottom < 380; // settled once: it does not jump as it fills
  function place() {
    if (!el.isConnected) return;
    const wide = el.offsetWidth;
    el.style.left = `${Math.max(8, box.left + wide > innerWidth - 8 ? Math.min(box.right, innerWidth - 8) - wide : box.left)}px`;
    el.style.bottom = up ? `${innerHeight - box.top + 4}px` : "";
    el.style.top = up ? "" : `${box.bottom + 4}px`;
    el.style.maxHeight = `${Math.max(140, Math.min(400, (up ? box.top : innerHeight - box.bottom) - 14))}px`;
  }
  const outside = (e) => { if (!el.contains(e.target) && !(own && at.contains(e.target))) closePopover(); };
  const keys = (e) => { // before a dialog's own, so that Escape closes this alone
    if (e.key === "Escape") escape();
    else if (!el.contains(document.activeElement) || !key(e)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  shut = () => {
    shut = null;
    window.removeEventListener("keydown", keys, true);
    window.removeEventListener("mousedown", outside, true);
    window.removeEventListener("resize", closePopover);
    window.removeEventListener("hashchange", closePopover);
    el.remove();
    if (at.isConnected) at.focus({ preventScroll: true });
  };
  document.body.appendChild(el);
  window.addEventListener("keydown", keys, true);
  window.addEventListener("mousedown", outside, true);
  window.addEventListener("resize", closePopover);
  window.addEventListener("hashchange", closePopover);
  return place;
}
