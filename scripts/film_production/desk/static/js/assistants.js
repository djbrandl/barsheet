// barsheet: "Who answers", at the top of Tools and keys (#/health): the assistants this desk can work with, which one answers when
// nothing else is chosen, and the dialog that sets one up: its key, its address, its model. All of it is this PC's, and no world's.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, clear, button, field, modal, errorText, toast, confirmDialog, spinner } from "./ui.js";
import { GEMINI, thisPc, assistants, choices, modelName, whyNot } from "./models.js";

const tokens = (n) => (n >= 1e6 ? `${+(n / 1e6).toFixed(1)} million` : n.toLocaleString("en-US"));

/** What a service says of one of its models, in a line. */
function modelWords(m) {
  return [m.tools === false ? "It cannot use tools, so it answers Ask and Check only." : m.tools ? "It can do every kind of work here." : "",
    m.sees === false ? "It cannot see pictures." : m.sees ? "It can see pictures." : "", m.context ? `It has room for ${tokens(m.context)} tokens.` : ""].filter(Boolean).join(" ");
}

/** `changed`: read the list again and draw what depends on it. */
export function whoAnswers(changed) {
  const set = thisPc().default;
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const can = choices(set).filter((m) => m);
  if (!can.includes(thisPc().answers)) can.unshift(thisPc().answers);
  const pick = h("select", { class: "select", attrs: { "aria-label": "Who answers" } },
    h("option", { value: "" }, "The first that is set up"),
    can.map((m) => h("option", { value: m }, `${modelName(m)}${whyNot(m) ? " (not set up)" : ""}`)));
  pick.value = set;
  pick.addEventListener("change", async () => {
    problem.textContent = "";
    pick.disabled = true;
    try {
      await api.assistantSet("default", { model: pick.value });
      await changed();
    } catch (e) {
      problem.textContent = errorText(e);
      pick.value = set;
      pick.disabled = false;
    }
  });
  return h("section", { class: "wa", attrs: { "aria-label": "Who answers" } },
    h("h1", { class: "section-title" }, "Who answers"),
    h("p", { class: "muted wa-lede" }, "The assistant that writes and answers on this PC. A world can choose another for a step, and you can in any conversation."),
    h("div", { class: "row wrap" }, pick, set ? null : h("span", { class: "muted" }, whyNot("") ? "Nobody answers yet: set one up below." : `Now: ${modelName("")}`)),
    problem,
    h("ul", { class: "wa-list" }, assistants().map((a) => row(a, changed))));
}

function row(a, changed) {
  const service = a.how === "service";
  const opens = service || (a.id === GEMINI && !a.why); // a program that is not here is set up outside the desk
  return h("li", { class: "wa-row" },
    h("div", { class: "wa-who" }, h("b", {}, a.title), a.model ? h("span", { class: "small muted" }, a.model) : null),
    h("div", { class: "small wa-state" }, a.why ? h("span", { class: "muted" }, service ? "Not set up" : a.why) : h("span", {}, "Ready"), h("div", { class: "muted" }, a.cost)),
    opens ? button(act("settings", a.why ? "Set up" : "Change"), { small: true, onClick: () => setUp(a, changed) }) : h("span", {}));
}

/** The dialog that sets `a` up; `changed` when it closes. */
export function setUp(a, changed) {
  const service = a.how === "service";
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const key = h("input", { class: "input", type: "password", autocomplete: "off", placeholder: a.key ? "One is in place. Type another to replace it" : "", dataset: { asks: "" } });
  const url = h("input", { class: "input", type: "text", placeholder: a.url || "http://127.0.0.1:8080/v1" });
  url.value = url.defaultValue = a.url || "";
  const name = h("input", { class: "input", type: "text", maxlength: "40" });
  name.value = name.defaultValue = a.id === "other" ? a.name : "";
  const listId = `models-${a.id}`;
  const list = h("datalist", { attrs: { id: listId } });
  const model = h("input", { class: "input", type: "text", autocomplete: "off", attrs: { list: listId } });
  model.value = model.defaultValue = a.model || "";
  const room = h("input", { class: "input", type: "number", min: "4096", step: "1024" });
  room.value = room.defaultValue = a.context ? String(a.context) : "";
  const said = h("div", { class: "small muted", attrs: { role: "status" } });
  let models = [];
  let busy = false;

  const describe = () => {
    const m = models.find((x) => x.id === model.value.trim());
    said.textContent = m ? modelWords(m) : models.length ? `${models.length} models. Click the box, or type part of a name.` : "";
  };
  model.addEventListener("input", describe);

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
    const got = await api.assistantModels(a.id);
    models = got.models;
    clear(list).append(...models.map((m) => h("option", { value: m.id }, m.tools === false ? "Ask and Check only" : m.name && m.name !== m.id ? m.name : "")));
    if (!model.value && models.length === 1) model.value = models[0].id;
    describe();
    if (got.why) problem.textContent = got.why;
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
    await api.assistantSet("set", { who: a.id, model: model.value.trim(), ...(a.context ? { context: room.value ? n : null } : {}), ...(a.id === "other" ? { name: name.value.trim() } : {}) });
    // the first one that works here is the one that answers: without it nobody would
    if (whyNot("") && model.value.trim()) await api.assistantSet("default", { model: a.id });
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
      field("Model", model, service ? "" : "Left empty: the one the program itself is set to."), list, said,
      a.context ? field("Room to work in, in tokens", room, a.id === "other" ? "As much as the server was started with." : "More holds a longer talk and more of the script, and takes more memory of the graphics card.") : null,
      problem),
    foot: [a.key ? button(act("remove", "Remove the key"), { kind: "ghost small", onClick: forget }) : null],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save"), kind: "primary", onClick: save }],
    onClose: () => { changed(); },
  });
  if (!a.why_named) run(find)();
}
