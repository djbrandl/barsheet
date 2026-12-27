// barsheet: "Who answers", at the top of Tools and keys (#/health): the assistants this desk can work with, which one answers when
// nothing else is chosen, and the dialog that sets one up: its key, its address, its model. All of it is this PC's, and no world's.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, clear, button, field, modal, errorText, toast, confirmDialog, spinner } from "./ui.js";
import { CLAUDE, thisPc, assistants, listed, modelName, notListed, parts, setLists, whyNot, withEffort } from "./models.js";
import { modelPick } from "./whopick.js";
import { flag } from "./kinds.js";

const tokens = (n) => (n >= 1e6 ? `${+(n / 1e6).toFixed(1)} million` : n.toLocaleString("en-US"));

/** What a service says of one of its models, in a line. */
function modelWords(m) {
  return [m.tools === false ? "It cannot use tools, so it answers Ask and Check only." : m.tools ? "It can do every kind of work here." : "",
    m.sees === false ? "It cannot see pictures." : m.sees ? "It can see pictures." : "", m.context ? `It has room for ${tokens(m.context)} tokens.` : ""].filter(Boolean).join(" ");
}

/** What stands in the way of a model that was chosen, after its name: nothing, most of the time. */
export const asItStands = (model) => (whyNot(model) ? " (not set up here)" : notListed(model) ? " (no longer offered)" : "");

/** `changed`: read the list again and draw what depends on it. */
export function whoAnswers(changed) {
  const set = thisPc().default;
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const pick = modelPick("Who answers", () => ({ now: set, model: set || thisPc().answers, extra: [["", "The first that is set up", ""]],
    done: async (model) => {
      problem.textContent = "";
      pick.el.disabled = true;
      try {
        await api.assistantSet("default", { model });
        await changed();
      } catch (e) {
        problem.textContent = errorText(e);
        pick.el.disabled = false;
      }
    } }));
  pick.say(set ? `${modelName(set)}${asItStands(set)}` : "The first that is set up");
  return h("section", { class: "wa", attrs: { "aria-label": "Who answers" } },
    h("h1", { class: "section-title" }, "Who answers"),
    h("p", { class: "muted wa-lede" }, "The assistant that writes and answers on this PC. A world can choose another for a step, and you can in any conversation."),
    h("div", { class: "row wrap" }, pick.el, set ? null : h("span", { class: "muted" }, whyNot("") ? "Nobody answers yet: set one up below." : `Now: ${modelName("")}`)),
    problem,
    h("ul", { class: "wa-list" }, assistants().map((a) => row(a, changed))));
}

function row(a, changed) {
  const service = a.how === "service";
  const opens = service || (a.id !== CLAUDE && !a.why); // a program that is not here is set up outside the desk
  return h("li", { class: "wa-row" },
    a.why ? flag("none", service ? "Not set up" : a.why) : flag("done", "Ready"),
    h("div", { class: "wa-who" }, h("b", {}, a.title), a.model ? h("span", { class: "small muted" }, `${modelName(a.id)}${asItStands(a.id)}`) : null),
    h("div", { class: "small wa-state" }, a.why && !service ? h("div", {}, a.why) : null, h("div", { class: "muted" }, a.cost)),
    opens ? button(act("settings", a.why ? "Set up" : "Change"), { small: true, onClick: () => setUp(a, changed) }) : h("span", {}));
}

/** The dialog that sets `a` up; `changed` when it closes. */
export function setUp(a, changed) {
  const service = a.how === "service";
  const unset = service ? "Choose one of its models" : "The program's own choice";
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const key = h("input", { class: "input", type: "password", autocomplete: "off", placeholder: a.key ? "One is in place. Type another to replace it" : "", dataset: { asks: "" } });
  const url = h("input", { class: "input", type: "text", placeholder: a.url || "http://127.0.0.1:8080/v1" });
  url.value = url.defaultValue = a.url || "";
  const name = h("input", { class: "input", type: "text", maxlength: "40" });
  name.value = name.defaultValue = a.id === "other" ? a.name : "";
  const own = a.model || a.first; // first: the one that answers when none is chosen
  let model = own ? withEffort(`${a.id}:${own}`, a.effort || "") : a.id; // a.id alone: none is chosen
  const pick = modelPick("Model", () => ({ only: a.id, now: model, model: parts(model).name ? model : null, reads: true, done: (m) => { model = m; describe(); kept.value = m; kept.dispatchEvent(new Event("input", { bubbles: true })); },
    extra: service || a.first ? [] : [[a.id, unset, ""]] }));
  const kept = h("input", { type: "text", hidden: true }); // so that closing with another model chosen asks first, as it does for words typed
  kept.value = kept.defaultValue = model;
  const room = h("input", { class: "input", type: "number", min: "4096", step: "1024" });
  room.value = room.defaultValue = a.context ? String(a.context) : "";
  const said = h("div", { class: "small muted", attrs: { role: "status" } });
  let busy = false;

  const describe = () => {
    const named = parts(model).name;
    pick.say(named ? `${modelName(model)}${notListed(model) ? " (not in its list)" : ""}` : unset);
    const m = named && listed(model);
    said.textContent = m ? modelWords(m) : "";
  };
  describe();

  /** What reaching it takes: saved before its models are asked for, since the desk does the asking. */
  async function reachable() {
    if (key.value.trim()) {
      await api.assistantSet("key", { who: a.id, key: key.value.trim() });
      key.value = "";
      key.placeholder = "It is in place. Type another to replace it";
    }
    if (a.moves && url.value.trim() !== url.defaultValue) {
      await api.assistantSet("set", { who: a.id, url: url.value.trim() });
      url.defaultValue = url.value.trim();
    }
  }
  async function find() {
    clear(said).append(spinner(), " Asking for its models");
    const { models, why } = await api.assistantModels(a.id);
    const before = thisPc().lists[a.id] || { at: null, models: [] };
    setLists({ ...thisPc().lists, [a.id]: { at: why ? before.at : Date.now() / 1000, why, old: false, models: why ? before.models : models } });
    if (!parts(model).name && service && models.length === 1) model = `${a.id}:${models[0].id}`;
    describe();
    if (why) problem.textContent = why;
    else if (!models.length) problem.textContent = "It answered, and it has no model yet.";
  }
  const run = (work) => async (...given) => {
    if (busy) return;
    busy = true;
    problem.textContent = "";
    try {
      await work(...given);
    } catch (e) {
      said.textContent = "";
      problem.textContent = errorText(e);
    }
    busy = false;
  };
  const connect = run(async () => { await reachable(); await find(); });
  const save = run(async (close) => {
    await reachable();
    const n = Number(room.value);
    const { name: chosen, effort } = parts(model);
    await api.assistantSet("set", { who: a.id, model: chosen, effort, ...(a.context ? { context: room.value ? n : null } : {}), ...(a.id === "other" ? { name: name.value.trim() } : {}) });
    // the first one that works here is the one that answers: without it nobody would
    if (whyNot("") && chosen) await api.assistantSet("default", { model: a.id });
    close();
    toast(`${a.title}: saved.`, "ok");
  });
  const forget = run(async () => {
    if (!await confirmDialog({ title: "Remove this key?", text: `The key for ${a.title} is deleted from this PC. It still works at ${a.goes_to || "its service"} until you withdraw it there.`, confirmLabel: "Remove the key", kind: "reject" })) return;
    await api.assistantSet("key", { who: a.id, key: "" });
    box.close();
    toast("The key is removed.", "ok");
  });

  const box = modal({
    title: a.title,
    body: h("div", { class: "col" },
      h("p", { class: "muted" }, a.cost),
      a.id === "other" ? field("Name", name, "What the pages call it.") : null,
      a.moves ? field("Address", url, a.id === "ollama" || a.id === "lmstudio" ? "Change it when it runs on another PC of your home network." : "Where it listens, up to and with /v1.") : null,
      a.needs_key || a.moves ? field(a.needs_key ? "Key" : "Key, if it asks for one", key, h("span", {}, "Kept in a file of its own on this PC, never in a world or a backup. ",
        a.key_page ? h("a", { href: a.key_page, target: "_blank", rel: "noopener noreferrer" }, "Get a key") : null)) : null,
      h("div", {}, button(act("refresh", "Find its models"), { small: true, onClick: connect })),
      field("Model", pick.el), kept, said,
      a.context ? field("Room to work in, in tokens", room, a.id === "other" ? "As much as the server was started with." : "More holds a longer talk and more of the script, and takes more memory of the graphics card.") : null,
      problem),
    foot: [a.key ? button(act("remove", "Remove the key"), { kind: "ghost small", onClick: forget }) : null],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save"), kind: "primary", onClick: save }],
    onClose: () => { changed(); },
  });
  if (!a.why_named && !(thisPc().lists[a.id] || { models: [] }).models.length) run(find)();
}
