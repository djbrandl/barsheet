// barsheet: the director's keys, one way for every page. A makes a video final, R sets it aside, N and P go to the next and
// previous, J opens the jump box. A and R press the item's own button (verdicts.js): Approve is
// one press with its Undo, Reject opens its dialog. A page marks what the keys act on: ruleItem on each take to pick or run that failed, ruleKey on its
// buttons, ruleThere on the way to a thing that is ruled where it opens. A view with step(dir) moves itself instead (the
// take and its versions on Shoot) and answers a sentence when there is nowhere to go; one with `byClick` is ruled another
// way, and says how. pageDialog marks a dialog that has its own address (a shot's): J opens over it as over a page.
//
// No key acts while a field has the cursor, with Ctrl, Alt or the Windows key, or under a dialog that offers no verdict.

import { isTyping, overlayOpen, toast } from "./ui.js";

const ACTS = { a: "approve", r: "reject", n: "next", p: "previous", j: "jump" };
const LETTER = { approve: "A", reject: "R" };
const DOES = { approve: "make it final", reject: "set it aside" };

/** What a key press asks for, or null. */
export function actOf(e) {
  if (e.defaultPrevented || e.repeat || e.isComposing || e.ctrlKey || e.metaKey || e.altKey || isTyping(e)) return null;
  return ACTS[String(e.key).toLowerCase()] || null;
}

// ----------------------------------------------------------------------------- what a page marks
/** The button that gives a verdict. */
export function ruleKey(btn, verdict) {
  btn.dataset.rule = verdict;
  btn.title = `Key: ${LETTER[verdict]}`;
  return btn;
}

/** One thing that offers a verdict. `key` finds it again after a redraw; `name` is what the keys call it. */
export function ruleItem(el, key, name) {
  Object.assign(el.dataset, { rules: key, ruleName: name });
  el.tabIndex = -1;
  el.setAttribute("role", "group");
  el.setAttribute("aria-label", name);
  return el;
}

/** The link in an item that leads to where it is ruled. */
export function ruleThere(el) {
  el.dataset.ruleThere = "";
  return el;
}

export function pageDialog(el) {
  el.dataset.pageDialog = "";
}

// ----------------------------------------------------------------------------- the keys
const TEXT = "textarea, select, [contenteditable], input:not([type=checkbox], [type=radio], [type=range], [type=file])";
const typedIn = new Set(); // the page's text and number boxes that were typed in

/** Whether a box of the page holds something typed there and not saved: leaving the page drops it. What is saved is the
 *  box's defaultValue: empty, or what the page set it to (the sound's fields on Cut). A box marked data-asks (the price
 *  calculator's) holds nothing to save. */
export function unsavedText() {
  for (const el of typedIn) if (!el.isConnected || el.value.trim() === el.defaultValue.trim()) typedIn.delete(el);
  return typedIn.size > 0;
}

/** The item A and R act on: the current one, else the only one, unless another was chosen and is gone (ruled elsewhere):
 *  that one's place is never passed on unseen. */
export function targetOf(list, current, gone) {
  return current || (list.length === 1 && !gone ? list[0] : null);
}

let said = null; // the last message of a key: the next one replaces it
function say(text) {
  if (said) said.remove();
  toast(text);
  said = document.getElementById("toasts").lastElementChild;
}

const NOTHING = "No video on this page waits for you. For you lists those that do.";

/** root: the page; dock: the conversation; view(): the page's module; jump(): opens the jump box. */
export function bindKeys({ root, dock, view, jump }) {
  const overlays = document.getElementById("overlays");
  let at = null; // {key, index} of the item the keys act on; kept when a redraw takes the focus with it
  let held = null; // the key being held down: its repeats must not run into the dialog it opened
  let strayed = false; // the last thing pressed was text in a field: if that field is gone, letters are not shortcuts
  let told = false;

  /** Where the keys act: the page, or the top dialog when it offers a verdict (a shot's), else nowhere. */
  const scope = () => {
    if (!overlayOpen()) return root;
    const top = overlays.lastElementChild;
    return top && top.querySelector("[data-rules]") ? top : null;
  };
  const itemsIn = (where) => [...where.querySelectorAll("[data-rules]")].filter((el) => el.offsetParent !== null);
  const currentOf = (list) => list.find((el) => el.contains(document.activeElement))
    || (at && document.activeElement === document.body ? list.find((el) => el.dataset.rules === at.key) : null) || null;
  const focus = (el) => (el.querySelector("[data-rule-there]") || el).focus({ preventScroll: true });
  const choose = (el) => {
    focus(el);
    el.scrollIntoView({ block: "nearest" });
  };

  const nothing = () => {
    const v = view();
    return say((v && v.byClick) || NOTHING);
  };

  function rule(where, verdict) {
    const v = view();
    if (where === root && v && v.rule) { // the one thing the page is about, ruled in its bar
      const answer = v.rule(verdict);
      if (answer !== false) return answer ? say(answer) : null;
    }
    const list = itemsIn(where);
    if (!list.length) return nothing();
    const gone = where === root && !!at && !list.some((el) => el.dataset.rules === at.key);
    const it = targetOf(list, currentOf(list), gone);
    if (!it) {
      choose(list[0]);
      return say(`${gone ? "The one you had chosen no longer waits. " : ""}${list[0].dataset.ruleName} is chosen now. Press ${LETTER[verdict]} again to ${DOES[verdict]}${list.length > 1 ? ", or N for the next" : ""}.`);
    }
    const btn = it.querySelector(`[data-rule="${verdict}"]`);
    if (!btn) {
      choose(it);
      return say(it.querySelector("[data-rule-there]") ? `${it.dataset.ruleName}: press Enter to open it, and choose there.`
        : `${it.dataset.ruleName}: there is nothing here to ${DOES[verdict].replace(" it", "")}.`);
    }
    if (btn.disabled) return say("The last verdict is still being written. Press again in a moment.");
    if (!it.contains(document.activeElement)) focus(it);
    return btn.click();
  }

  function move(where, dir) {
    const v = view();
    if (where === root && v && v.step) {
      if (unsavedText()) return say("Something typed on this page is not saved. Save it or clear it, then go on.");
      const said = v.step(dir);
      return said ? say(said) : null;
    }
    const list = itemsIn(where);
    if (!list.length) return nothing();
    const cur = currentOf(list);
    const active = document.activeElement;
    let i;
    if (cur) i = list.indexOf(cur) + dir;
    else if (where !== active && where.contains(active)) {
      const past = list.findIndex((el) => active.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING);
      i = (past < 0 ? list.length : past) + (dir > 0 ? 0 : -1);
    } else if (at && where === root) i = dir > 0 ? at.index : at.index - 1; // it was ruled: the next took its place
    else i = dir > 0 ? 0 : list.length - 1;
    if (list[i]) return choose(list[i]);
    choose(list[dir > 0 ? list.length - 1 : 0]);
    return say(dir > 0 ? "That is the last one here." : "That is the first one here.");
  }

  document.addEventListener("focusin", (e) => {
    if (overlays.contains(e.target)) return;
    const el = e.target.closest("[data-rules]");
    at = el && root.contains(el) ? { key: el.dataset.rules, index: itemsIn(root).indexOf(el) } : null;
  });
  document.addEventListener("pointerdown", (e) => {
    strayed = told = false;
    if (!overlays.contains(e.target)) at = null;
  }, true);
  window.addEventListener("hashchange", () => { at = null; });
  // a redraw takes the ring away with the item: put it back on the same item
  new MutationObserver(() => {
    if (!at || document.activeElement !== document.body || overlayOpen()) return;
    const el = itemsIn(root).find((x) => x.dataset.rules === at.key);
    if (el) focus(el);
  }).observe(root, { childList: true, subtree: true });
  root.addEventListener("input", (e) => { if (e.target.matches("textarea, input[type=text], input[type=number]:not([data-asks])")) typedIn.add(e.target); });

  const mayJump = () => !overlayOpen() || !!(overlays.lastElementChild && overlays.lastElementChild.querySelector("[data-page-dialog]"));
  const letter = (e) => String(e.key).toLowerCase();
  document.addEventListener("keyup", (e) => { if (letter(e) === held) held = null; }, true);
  window.addEventListener("blur", () => { held = null; });
  document.addEventListener("keydown", (e) => {
    if (e.repeat && held && letter(e) === held) {
      e.preventDefault();
      e.stopPropagation();
      return;
    }
    if (["Tab", "Enter", "Escape"].includes(e.key)) strayed = told = false;
    else if (letter(e).length === 1 && e.target.matches && e.target.matches(TEXT)) strayed = true;
  }, true);
  document.addEventListener("keydown", (e) => {
    const act = actOf(e);
    if (!act) return;
    if (strayed) {
      if (!told) say("The page changed while you were typing. Click it, or press Tab, before using the keys.");
      told = true;
      return;
    }
    if (act === "jump" ? !mayJump() : dock.contains(e.target) || (e.target.closest && e.target.closest(".top-menu"))) return;
    const where = scope();
    if (!where && act !== "jump") return;
    e.preventDefault(); // else the letter lands in the dialog's note
    held = letter(e);
    if (act === "jump") jump();
    else if (act === "next" || act === "previous") move(where, act === "next" ? 1 : -1);
    else rule(where, act);
  });
}
