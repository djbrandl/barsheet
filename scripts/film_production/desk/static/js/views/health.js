// barsheet: Tools and keys (#/health), outside any world. Who answers on this PC (assistants.js), then one row per tool: what it is for, what it is wired to,
// whether it answers, whether its key is there, and what cannot run now. The server looks (desk/tool_health.py); this
// page shows it, and sets up what a tool needs: its key, or where ComfyUI is. It looks once when opened, again on "Check again" and
// after a change, never by itself.

import { act } from "../icons.js";
import { api } from "../api.js";
import { whoAnswers } from "../assistants.js";
import { flag } from "../kinds.js";
import { h, clear, fmt, button, field, modal, errorText, spinner, toast, confirmDialog } from "../ui.js";

const WIRED = { live: "live", test: "stand-in", none: "not set up" }; // the top bar's words
const LOOK = { yes: "done", no: "failed", untried: "ready", none: "off" }; // the mark of what was found
const COLUMNS = ["Tool", "Wired to", "Reachable", "Key", ""]; // the last: its set-up

let live = null; // {el, ctx, seq}

function fact(label, x) {
  return h("td", { attrs: { "data-label": label } },
    h("div", { class: "st" }, flag(LOOK[x && x.state] || "ready", x ? x.label : "not known"), x && x.state === "no" && x.label !== "no" ? h("span", { class: "hp-no" }, x.label) : null),
    x && x.note ? h("div", { class: "small faint" }, x.note) : null);
}

/** What is known of a plan's quota: what is left is not asked for (that is a call to Google), so the last refusal and what went through since. */
const TURNED_AWAY = {
  quota: "said the plan was used up", turned: "turned a review away for the moment, which says nothing of the plan",
  signin: "was not signed in", credits: "reported paid credits",
};
export function planWords(p) {
  if (!p) return "";
  const met = Array.isArray(p.refusals) ? p.refusals : [];
  const reviews = (n) => (n ? `${n} ${n === 1 ? "review has" : "reviews have"} gone through` : "no review has gone through");
  const out = met.map((r) => `On ${fmt.datetime(r.at) || r.at} it ${TURNED_AWAY[r.kind] || "refused a review"}${r.item ? ` (${r.item}, in ${r.world})` : ""}${r.words ? `: "${r.words}"` : ""}. Since then ${reviews(r.since)}.`);
  if (!met.some((r) => r.kind === "quota")) out.push(`It has not said so far that the plan is used up${met.length ? "" : `; ${reviews(p.through)}`}.`);
  return `What is left of the plan is not looked up here. ${out.join(" ")}`;
}

/** The dialog that sets a tool up; `again`: look at the tools once more. */
function setUp(t, again) {
  const s = t.sets;
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  const send = async (body, words) => {
    problem.textContent = "";
    try {
      await api.toolSet(t.id, body);
    } catch (e) {
      return void (problem.textContent = errorText(e));
    }
    box.close();
    toast(words, "ok");
    again();
  };
  const input = (value, placeholder, type = "text") => {
    const el = h("input", { class: "input", type, autocomplete: "off", placeholder });
    el.value = el.defaultValue = value;
    return el;
  };
  let body, save, foot = [];
  if (s.folder === undefined) {
    const key = input("", s.key ? "One is in place. Type another to replace it" : "", "password");
    body = [s.env ? h("p", { class: "warn" }, `The variable ${s.env} is set on this PC, and it goes before a key saved here.`) : null,
      field("Key", key, h("span", {}, "Kept in a file of its own on this PC, never in a world or a backup. ", h("a", { href: s.page, target: "_blank", rel: "noopener noreferrer" }, "Get a key")))];
    save = () => (key.value.trim() ? send({ key: key.value.trim() }, `${t.name}: saved.`) : void (problem.textContent = "Type the key first."));
    if (s.key) foot = [button(act("remove", "Remove the key"), { kind: "ghost small", onClick: async () => {
      if (await confirmDialog({ title: "Remove this key?", text: `The key for ${t.name} is deleted from this PC. It still works at ${t.name} until you withdraw it there.`, confirmLabel: "Remove the key", kind: "reject" })) send({ key: "" }, "The key is removed.");
    } })];
  } else {
    const folder = input(s.folder, "C:/Users/you/Documents/ComfyUI");
    const url = input(s.url, "http://localhost:8188");
    body = [s.env.length ? h("p", { class: "warn" }, `${s.env.join(" and ")} ${s.env.length === 1 ? "is a variable" : "are variables"} set on this PC, which goes before what is saved here.`) : null,
      field("Folder", folder, "The one that has the folders models and output in it."),
      field("Address", url, "As ComfyUI says it when it starts: the desktop app's is http://localhost:8000, the other's http://localhost:8188.")];
    save = () => send({ folder: folder.value, url: url.value }, "ComfyUI: saved.");
  }
  const box = modal({ title: t.name, body: h("div", { class: "col" }, h("p", { class: "muted" }, `${t.use}.`), body, problem), foot,
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save"), kind: "primary", onClick: save }] });
}

function toolRows(t, again) {
  const blocked = Array.isArray(t.blocked) ? t.blocked : [];
  return h("tbody", {},
    h("tr", {},
      h("th", { attrs: { scope: "row" } }, t.name, t.use ? h("div", { class: "small faint" }, t.use) : null),
      h("td", { attrs: { "data-label": COLUMNS[1] } }, h("span", { class: "st" }, flag(t.wired === "live" ? "done" : t.wired === "none" ? "none" : "ready", WIRED[t.wired] || "not known", { alone: t.wired !== "test" }), t.wired === "test" ? WIRED.test : null)),
      fact(COLUMNS[2], t.reach),
      fact(COLUMNS[3], t.key),
      h("td", { class: "hp-set" }, t.sets ? button(act("settings", t.sets.key || t.sets.folder ? "Change" : "Set up"), { small: true, onClick: () => setUp(t, again) }) : null)),
    t.build ? h("tr", { class: "hp-plan" }, h("td", { attrs: { colspan: "5" }, class: "small warn" }, t.build)) : null,
    t.plan ? h("tr", { class: "hp-plan" }, h("td", { attrs: { colspan: "5" }, class: "small" }, planWords(t.plan))) : null,
    blocked.map((b) => h("tr", { class: "hp-blocked" }, h("td", { attrs: { colspan: "5" } }, h("b", {}, `Cannot run now: ${b.work}. `), b.why.join(" ")))));
}

/** All clear only when every tool was looked at: what was not tried or not checked is counted beside it. */
function headline(tools) {
  const n = tools.filter((t) => t.blocked && t.blocked.length).length;
  const unknown = tools.filter((t) => !t.wired).length;
  const untried = tools.filter((t) => t.wired && t.reach && t.reach.state === "untried").length;
  const looked = tools.length - unknown - untried;
  const parts = [n ? `${n} of ${tools.length} tools have something that cannot run now.`
    : looked === tools.length ? "Nothing found that stops a tool from running."
      : `Nothing found in the way of ${looked} of ${tools.length} tools.`];
  if (untried) parts.push(`${untried} not tried.`);
  if (unknown) parts.push(`${unknown} could not be checked.`);
  return parts.join(" ");
}

async function look(L) {
  const mine = ++L.seq;
  clear(L.el).appendChild(h("div", { class: "muted" }, spinner(), " Looking at each tool..."));
  let d;
  try {
    [d] = await Promise.all([api.healthTools(), L.ctx.refreshHealth()]);
  } catch (e) {
    if (live !== L || mine !== L.seq) return;
    clear(L.el).appendChild(h("div", { class: "col" },
      h("div", { class: "banner red" }, errorText(e)),
      h("div", {}, button(act("refresh", "Check again"), { kind: "small", onClick: () => look(L) }))));
    return;
  }
  if (live !== L || mine !== L.seq) return;
  const tools = Array.isArray(d.tools) ? d.tools : [];
  const who = h("div", {});
  const draw = () => clear(who).appendChild(whoAnswers(async () => { await L.ctx.refreshHealth(); if (live === L) draw(); }));
  draw();
  clear(L.el).appendChild(h("div", { class: "pf" }, who,
    h("div", { class: "row wrap pf-top" },
      h("h2", { class: "section-title" }, headline(tools)),
      h("span", { class: "spacer" }),
      h("span", { class: "small faint" }, `checked ${fmt.datetime(new Date().toISOString())}`),
      button(act("refresh", "Check again"), { kind: "small", onClick: () => look(L) })),
    h("table", { class: "hp" },
      h("thead", {}, h("tr", {}, COLUMNS.map((c) => h("th", { attrs: { scope: "col" } }, c)))),
      tools.map((t) => toolRows(t, () => { if (live === L) look(L); }))),
    h("p", { class: "small muted" }, "A service on the internet is tried by opening a connection and closing it: no key, no request, no charge. A key is looked for by name and never opened, so a key in place can still be refused.")));
}

export default {
  async mount(el, ctx) {
    live = { el, ctx, seq: 0 };
    await look(live);
  },
  update(ctx) {
    if (live) live.ctx = ctx;
  },
  unmount() {
    live = null;
  },
};
