// barsheet: who does this one. Every press that hands work to an AI has an arrow at its end (icons.js, byAi): it opens the list of
// the models that can take it, and the one chosen there does that press and what follows from it. A plain press goes to the one whose
// name is on it. models.js holds the choice while the press is under way; claude.js reads it when the work is handed over.

import { act, face } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, field, modal, errorText, setWhoPicker } from "./ui.js";
import { assistants, assistantOf, choices, costWords, doing, modelName, pressed, remember, whyNot } from "./models.js";

/** What can take a press: `reads`: it changes nothing, so one that only answers can too; `not`: the assistant it is about. */
const able = (asks) => choices().filter((m) => !whyNot(m) && (asks.reads || assistantOf(m).acts) && assistantOf(m).id !== asks.not);

let shut = null; // closes the open list

/** The list at a press. asks: what its label says of it; run(model): carry it out with that one. */
function openWho(at, asks, run) {
  if (shut) shut();
  const list = able(asks);
  const now = modelName(doing());
  const pick = (go) => { shut(); go(); };
  const row = (words, sub, go) => h("button", { class: "who-row", type: "button", attrs: { role: "menuitem" }, on: { click: () => pick(go) } }, h("span", {}, words), sub ? h("span", { class: "small muted" }, sub) : null);
  const el = h("div", { class: "who-list", attrs: { role: "menu", "aria-label": "Who does this one" } },
    h("div", { class: "more-head" }, list.length ? "Who does this one" : "Nobody here can do this yet"),
    list.map((m) => row(modelName(m), [asks.not || modelName(m) !== now ? "" : "As set.", costWords(m)].filter(Boolean).join(" "), () => run(m))),
    services().length ? row("Another model...", "By name, from one that is set up", () => anotherModel((m) => run(m), asks)) : null,
    row("Set up another", "", () => { location.hash = "#/health"; }));
  const outside = (e) => { if (!el.contains(e.target)) shut(); };
  const keys = (e) => { // before a dialog's own: Escape closes the list alone
    const rows = [...el.querySelectorAll(".who-row")];
    const i = rows.indexOf(document.activeElement);
    if (e.key === "Escape" || e.key === "Tab") shut();
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") rows[(i + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length].focus();
    else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  };
  shut = () => {
    shut = null;
    window.removeEventListener("keydown", keys, true);
    window.removeEventListener("mousedown", outside, true);
    window.removeEventListener("resize", shut);
    el.remove();
    if (at.isConnected) at.focus({ preventScroll: true });
  };
  const box = at.getBoundingClientRect(); // before it is on the page: the menu it stands in may close
  document.body.appendChild(el);
  const up = box.bottom + 4 + el.offsetHeight > innerHeight && box.top > innerHeight - box.bottom;
  el.style.left = `${Math.max(8, Math.min(box.left, innerWidth - el.offsetWidth - 8))}px`;
  if (up) el.style.bottom = `${innerHeight - box.top + 4}px`;
  else el.style.top = `${box.bottom + 4}px`;
  el.style.maxHeight = `${Math.max(140, (up ? box.top : innerHeight - box.bottom) - 14)}px`;
  window.addEventListener("keydown", keys, true);
  window.addEventListener("mousedown", outside, true);
  window.addEventListener("resize", shut);
  el.querySelector(".who-row").focus();
}

/** The assistants whose models are chosen by name. */
const services = () => assistants().filter((a) => a.how === "service" && !a.why_named);

/** Name any model of an assistant that is set up; done("<assistant>:<model>"). It stays in every list of this browser. */
export function anotherModel(done, asks = {}) {
  const who = h("select", { class: "select" }, services().filter((a) => a.id !== asks.not).map((a) => h("option", { value: a.id }, a.title)));
  const list = h("datalist", { attrs: { id: "who-models" } });
  const model = h("input", { class: "input", type: "text", autocomplete: "off", attrs: { list: "who-models" } });
  const said = h("div", { class: "small muted", attrs: { role: "status" } });
  let seq = 0;
  let known = [];
  const read = async () => {
    const mine = ++seq;
    known = [];
    said.textContent = "Asking for its models";
    try {
      const got = await api.assistantModels(who.value);
      if (mine !== seq) return;
      known = got.models;
      clear(list).append(...known.map((m) => h("option", { value: m.id }, m.name && m.name !== m.id ? m.name : "")));
      said.textContent = got.why || `${known.length} models. Click the box, or type part of a name.`;
    } catch (e) {
      if (mine === seq) said.textContent = errorText(e);
    }
  };
  who.addEventListener("change", () => { model.value = ""; read(); });
  modal({
    title: "Another model",
    body: h("div", { class: "col" }, field("From", who), field("Model", model), list, said),
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("accept", "Use it"), kind: "primary", onClick: (close) => {
      const name = model.value.trim();
      if (!name) return void (said.textContent = "Name a model first.");
      const m = known.find((x) => x.id === name);
      if (m && m.tools === false && !asks.reads) return void (said.textContent = `${name} cannot use tools, so it can only answer. Choose another for this.`);
      const chosen = `${who.value}:${name}`;
      remember(chosen);
      close();
      done(chosen);
    } }],
  });
  read();
}

/** A choice inside a sentence, for work that begins by itself later: "Have [Claude] write its prompt". value(): the model, or null as set. */
export function whoSelect(onChange = () => {}) {
  const others = able({}).filter((m) => modelName(m) !== modelName(doing()));
  const el = h("select", { class: "select who-in", attrs: { "aria-label": "Who does it" } },
    h("option", { value: "as set" }, modelName(doing())), others.map((m) => h("option", { value: m }, modelName(m))));
  const value = () => (others.includes(el.value) ? el.value : null);
  el.addEventListener("change", () => onChange(value()));
  return { el, value, set: (m) => { if (others.includes(m)) el.value = m; } };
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
