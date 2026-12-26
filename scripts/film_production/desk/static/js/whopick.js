// barsheet: the menu of models, the same wherever one is chosen: who does one press (the arrow at the end of every press that hands work to
// an AI, icons.js byAi), who answers a conversation, a step, this PC, and which model a service uses. One assistant at a time, a line per
// model; the exact versions, a search and what is not set up yet are one press further. It fills itself from what each assistant lists
// (models.js groups; the server asks them). A plain press goes to the one whose name is on it; models.js holds the choice while a press is
// under way, and claude.js reads it when the work is handed over.

import { face, icon } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, errorText, setWhoPicker } from "./ui.js";
import { EFFORTS, assistants, costShort, costWords, doing, effortIn, effortsOf, groups, listsOld, modelName, parts, pressed, remember, setLists, whyNot, withEffort } from "./models.js";

const FIND_FROM = 10; // more exact models than this get a box to find one by its name
const NAME = /^[A-Za-z0-9][\w./:@+ -]{0,158}$/; // as the server takes one
const day = (at) => {
  const d = new Date(at * 1000);
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString() ? `today, ${time}` : `${d.toLocaleDateString([], { day: "numeric", month: "long" })}, ${time}`;
};

let shut = null; // closes the open menu

/**
 * The menu at `at`. done(value): what was chosen, as a world writes it. title: what it chooses, head: said at its top when the page does not;
 * now: the value whose line is checked; model: the one in effect, whose effort is shown and changed ("" is this PC's own; null: none, the
 * effort is for the one chosen next); extra: lines of its own above the rest, [value, name, note]; only, not: groups(); reads: one without
 * tools will do; setUp(assistant): sets one up from here, else Tools and keys does.
 */
export function openModels(at, { title, head = "", now = null, model = null, extra = [], only = null, not = null, reads = false, setUp = null, done }) {
  if (shut) shut();
  const inUse = model !== null ? model : now;
  let effort = inUse === null ? "" : effortIn(inUse);
  let tab = only || (inUse === null ? "" : parts(inUse).who);
  let view = "main"; // "all": every model of the tab by its own name; "more": the assistants that are not set up
  let asking = false;
  let problem = "";
  const find = h("input", { class: "input who-find", type: "search", placeholder: "Find a model", autocomplete: "off", dataset: { at: "find" }, attrs: { "aria-label": "Find a model by name" } });
  const el = h("div", { class: "who-list", tabindex: "-1", attrs: { role: "dialog", "aria-label": title } });
  const list = h("div", { class: "who-rows" });

  const pick = (value, efforts) => {
    if (parts(value).name) remember(value);
    shut();
    done(effort === effortIn(value) || (effort && !efforts.includes(effort)) ? value : withEffort(value, effort));
  };
  const row = (key, name, note, go, { on = false, off = false, tip = "", onward = false } = {}) => h("button", { class: `who-row${on ? " now" : ""}`, type: "button", disabled: off, title: tip,
    dataset: { at: key }, attrs: on ? { "aria-current": "true" } : {}, on: { click: go } },
    h("span", { class: "who-mark" }, on ? icon("check") : null), h("span", { class: "who-name truncate" }, name), note ? h("span", { class: "who-note truncate" }, note) : null, onward ? icon("onward") : null);
  const iconPress = (key, name, label, go, more = {}) => h("button", { class: "who-press", type: "button", title: label, dataset: { at: key }, attrs: { "aria-label": label }, on: { click: go }, ...more }, icon(name));
  const go = (to) => { view = to; find.value = ""; paint(); const first = to === "all" && !find.hidden ? find : el.querySelector(".who-row"); if (first) first.focus(); };

  const modelRow = (m) => {
    const off = m.tools === false && !reads;
    const lacks = effort && !m.efforts.includes(effort);
    return row(m.value, m.name, off ? "questions only" : lacks && m.efforts.length ? `not at ${wordOf(effort)}` : m.note, () => pick(m.value, m.efforts),
      { on: !!now && withEffort(now, "") === withEffort(m.value, ""), off, tip: off ? `${m.tip}. It cannot use tools, so it only answers questions` : m.tip });
  };
  const wordOf = (e) => (EFFORTS.find(([x]) => x === e) || ["", e])[1].toLowerCase();

  /** A model its list does not show, by the name typed. */
  const byName = (g, typed) => {
    const value = g.service ? `${g.id}:${typed}` : typed;
    if (!(g.service ? NAME.test(typed) : g.id === "claude" && /^claude-[a-z0-9][a-z0-9.-]*$/.test(typed)) || g.all.some((m) => m.id === typed)) return null;
    return row("by name", `Use "${typed}"`, "not in its list", () => pick(value, []));
  };

  /** The one line at the top: the assistants, or the way back from a page further in. */
  function bar(all, g, lacking) {
    if (view !== "main") {
      const words = view === "more" ? "Set up another" : `All ${g.name} models`;
      return h("div", { class: "who-bar" }, iconPress("back", "back", "Back", () => go("main")), view === "all" && !find.hidden ? find : h("span", { class: "who-said" }, words));
    }
    if (only) return null;
    return h("div", { class: "who-bar" }, h("div", { class: "who-tabs", attrs: { role: "tablist", "aria-label": "Whose models" } },
      all.map((x) => h("button", { class: "who-tab", type: "button", title: x.title, dataset: { at: `tab ${x.id}` }, attrs: { role: "tab", "aria-selected": String(x === g) }, on: { click: () => { tab = x.id; paint(); } } }, x.name))),
    lacking.length ? iconPress("more", "add", "Set up another", () => go("more")) : null);
  }

  /** How hard it thinks: of the model in effect, at once; of another, with the choice of it. */
  function efforts(g) {
    const takes = new Set([...g.main, ...g.all].flatMap((m) => m.efforts));
    if (!takes.size) return null;
    const mine = model !== null && parts(model).who === g.id ? effortsOf(model) : null;
    const part = (value, words) => h("button", { class: "who-effort", type: "button", dataset: { at: `effort ${value}` }, attrs: { "aria-pressed": String(effort === value) },
      title: !value ? "As the model has it" : mine && !mine.includes(value) ? `Not for ${modelName(withEffort(model, ""))}: for the one you choose next` : "", on: { click: () => {
        if (value === effort) return;
        effort = value;
        if (mine && (!value || mine.includes(value))) {
          model = withEffort(model, value);
          if (now !== null) now = model;
          done(model);
        }
        paint();
      } } }, words);
    return h("div", { class: "who-hard" }, h("div", { class: "who-label", title: "How hard it thinks before it answers" }, "Effort"),
      h("div", { class: "who-efforts", attrs: { role: "group", "aria-label": "Effort: how hard it thinks" } }, part("", "Auto"), EFFORTS.filter(([e]) => takes.has(e)).map(([e, words, short]) => part(e, short || words))));
  }

  function paint() {
    const held = el.contains(document.activeElement) ? document.activeElement.dataset.at : null;
    const all = groups({ only, not, keep: inUse, reads });
    const g = all.find((x) => x.id === tab) || all[0] || null;
    const lacking = only ? [] : assistants().filter((a) => a.why && !all.some((x) => x.id === a.id) && a.id !== not);
    const typed = find.value.trim();
    find.hidden = !g || g.all.length <= FIND_FROM && !g.service;
    clear(list);
    if (view === "more") {
      add(list, lacking.map((a) => row(`set up ${a.id}`, a.title, "", () => { shut(); if (setUp) setUp(a); else location.hash = "#/health"; })));
    } else if (!g) {
      add(list, h("div", { class: "who-why" }, "Nobody here can do this yet."));
    } else if (view === "all") {
      const found = g.all.filter((m) => `${m.name} ${m.id}`.toLowerCase().includes(typed.toLowerCase()));
      add(list, found.map(modelRow), byName(g, typed));
      if (!list.firstChild) add(list, h("div", { class: "who-why" }, typed ? "No model has that in its name." : "Type the name of one of its models."));
    } else {
      add(list, g.why ? h("div", { class: "who-why warn" }, g.at ? `${g.why} This is its list of ${day(g.at)}.` : g.why) : null, g.main.map(modelRow),
        !g.main.length && !g.why ? h("div", { class: "who-why" }, asking ? "Asking for its models" : g.at ? "It has no model that can answer." : "It has not answered yet.") : null,
        g.all.length || g.service ? row("all", "All models", g.all.length ? String(g.all.length) : "", () => go("all"), { onward: true, tip: "Every version by its own name. One chosen there stays that one when a newer comes out" }) : null);
    }
    const last = g && g.at ? ` Read ${day(g.at)}` : "";
    clear(el);
    add(el, head ? h("div", { class: "who-head" }, head) : null,
      view === "main" && extra.length ? h("div", { class: "who-own" }, extra.map(([value, name, note]) => row(`own ${value}`, name, note, () => { shut(); done(value); }, { on: now === value }))) : null,
      bar(all, g, lacking), list, g && view !== "more" ? efforts(g) : null,
      g && view !== "more" ? h("div", { class: "who-foot", attrs: { role: "status" } }, h("span", { class: "truncate", title: costWords(g.id) }, problem || (asking ? "Asking for the models" : costShort(g.id))),
        iconPress("refresh", "refresh", `Refresh the models.${last}`, () => refresh(true), { disabled: asking })) : null);
    if (held !== null && held !== undefined) ([...el.querySelectorAll("[data-at]")].find((x) => x.dataset.at === held && !x.disabled) || el.querySelector(".who-row") || el).focus();
    place();
  }

  async function refresh(all) {
    if (asking) return;
    asking = true;
    problem = "";
    paint();
    try {
      setLists(await api.assistantLists(all));
    } catch (e) {
      problem = errorText(e);
    }
    asking = false;
    if (el.isConnected) paint();
  }

  const outside = (e) => { if (!el.contains(e.target)) shut(); };
  const keys = (e) => { // before a dialog's own: Escape goes back or closes the menu alone, and Tab stays in it
    if (!el.contains(document.activeElement) && e.key !== "Escape") return;
    const step = (all, by) => { const i = all.indexOf(document.activeElement); if (all.length) all[(i + by + all.length) % all.length].focus(); };
    const those = (which) => [...el.querySelectorAll(which)].filter((x) => !x.disabled);
    const strip = [".who-tab", ".who-effort"].find((x) => those(x).includes(document.activeElement));
    if (e.key === "Escape") { if (view === "main") shut(); else go("main"); }
    else if (e.key === "Tab") step(those("button, input"), e.shiftKey ? -1 : 1);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") step(those(".who-row"), e.key === "ArrowDown" ? 1 : -1);
    else if (strip && (e.key === "ArrowRight" || e.key === "ArrowLeft")) step(those(strip), e.key === "ArrowRight" ? 1 : -1);
    else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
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
  const close = () => shut && shut();
  shut = () => {
    shut = null;
    window.removeEventListener("keydown", keys, true);
    window.removeEventListener("mousedown", outside, true);
    window.removeEventListener("resize", close);
    window.removeEventListener("hashchange", close);
    el.remove();
    if (at.isConnected) at.focus({ preventScroll: true });
  };
  find.addEventListener("input", paint);
  document.body.appendChild(el);
  paint();
  window.addEventListener("keydown", keys, true);
  window.addEventListener("mousedown", outside, true);
  window.addEventListener("resize", close);
  window.addEventListener("hashchange", close);
  const first = el.querySelector(".who-row.now") || el.querySelector(".who-row");
  (first || el).focus();
  if (listsOld()) refresh(false);
}

/** The menu at a press: who does this one. asks: what its label says of it; run(model): carry it out with that one. */
function openWho(at, asks, run) {
  const set = whyNot("") && !doing() ? null : doing();
  openModels(at, { title: "Who does this one", head: "Do this one with", now: set === null ? null : set || modelOf(set), not: asks.not, reads: asks.reads, done: run });
}
/** This PC's own by its name, so that its line is checked. */
const modelOf = (model) => withEffort(model, parts(model).effort);

/** A choice that stands on a page: a press that says the model and opens the list. asks(): what openModels takes, as things are now.
 *  -> {el, say(words)} */
export function modelPick(label, asks) {
  const words = h("span", { class: "truncate" });
  const el = h("button", { class: "select model-pick", type: "button", attrs: { "aria-haspopup": "dialog" }, on: { click: () => openModels(el, { title: label, ...asks() }) } }, words, icon("down"));
  const say = (text) => { if (words.textContent !== text) { words.textContent = text; el.setAttribute("aria-label", `${label}: ${text}`); el.title = text; } };
  return { el, say };
}

/** A choice inside a sentence, for work that begins by itself later: "Have [Claude] write its prompt". value(): the model, or null as set. */
export function whoSelect(onChange = () => {}) {
  let one = null;
  const paint = () => pick.say(modelName(one === null ? doing() : one));
  const pick = modelPick("Who does it", () => ({ now: one === null ? "as set" : one, model: one === null ? doing() : one, extra: [["as set", "As set", modelName(doing())]],
    done: (m) => { one = m === "as set" ? null : m; paint(); onChange(one); } }));
  pick.el.classList.add("who-in");
  paint();
  return { el: pick.el, value: () => one, set: (m) => { if (m && !whyNot(m)) { one = m; paint(); } } };
}

/** What a press with an arrow does: on the arrow, or with the Down key, the list; else the press itself. */
setWhoPicker((e, btn, asks, onClick) => {
  const by = (model) => pressed(model, () => onClick({ currentTarget: btn, target: btn, preventDefault() {}, stopPropagation() {} }));
  openWho(btn, asks, by);
});

/** A row or a button drawn by hand gets the same arrow. */
export function withArrow(el, asks, onClick) {
  const arrow = face({ words: "", asks }).pop();
  add(el, arrow);
  arrow.addEventListener("click", (e) => { e.stopPropagation(); openWho(el, asks, (m) => pressed(m, onClick)); });
  return el;
}
