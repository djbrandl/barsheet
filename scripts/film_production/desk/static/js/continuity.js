// barsheet: a scene's continuity on the Storyboard: its time of day, the props nobody carries and, for each cast member in
// it, wardrobe, props and injuries, held against the film's earlier scenes by the ledger. A clash names both scenes;
// the director corrects a value or says why it changes there. The same, to read beside a job's prompt, on Shoot.

import { act } from "./icons.js";
import { h, button, modal } from "./ui.js";
import { fieldForm } from "./form.js";
import { draftButton } from "./routines.js";
import { titleOf } from "./names.js";
import { fieldOf } from "./kinds.js";

const FIELDS = ["wardrobe", "props", "injuries"].map((k) => [k, fieldOf("scene", k).label]);
const earlier = (b, none) => (b ? `Before this, in ${b.scene} (${b.name}): ${b.value}.` : none || "No earlier scene says.");

/** The two controls of one thing: its value, and why it changes here once an earlier scene says something of it. */
function pair(key, label, value, why, before, { none, ...extra } = {}) {
  const drops = why ? " Another value here drops the reason below: say it again if it still holds." : "";
  return [
    { key, label, kind: "text", hint: earlier(before, none) + drops, ...extra },
    ...(before || why ? [{ key: `${key}_why`, label: `${label}: why it changes here`, kind: "text", hint: `A few words, when the change is meant. It is then no clash. It goes when ${label.toLowerCase()} is changed later.` }] : []),
  ];
}

function edit(ctx, title, form) {
  const body = h("div", { class: "fm-dialog" });
  const m = modal({ title, body, wide: true });
  body.appendChild(fieldForm({ project: ctx.project, op: "continuity.set", ...form, onSaved: (res) => {
    if (!res.unsaved) m.close();
    ctx.refreshAll().catch(() => {});
  } }).el);
  const first = body.querySelector("input:not([type=checkbox]), select");
  if (first) first.focus();
}

const editTime = (ctx, sc, c) => edit(ctx, `Time of day: ${sc.name || sc.id}`, {
  fixed: { sid: sc.id }, values: { time: c.time, time_why: c.time_why, new_day: c.new_day },
  fields: [
    ...pair("time", "Time of day", c.time, c.time_why, c.before, { kind: "select", options: [["", "(not said)"], ...c.times.map((t) => [t, t])] }),
    { key: "new_day", kind: "bool", boxText: "this scene starts a new day", hint: "An earlier hour is then no clash. A morning after a night is the next day by itself." },
  ],
});

const editProps = (ctx, sc, c) => edit(ctx, `Loose props in ${sc.name || sc.id}`, {
  fixed: { sid: sc.id }, values: { scene_props: c.scene_props, scene_props_why: c.scene_props_why },
  fields: pair("scene_props", "Loose props", c.scene_props, c.scene_props_why, c.scene_props_before, { none: "No earlier scene in the same place says." }),
});

const editPerson = (ctx, sc, e) => edit(ctx, `${e.name} in ${sc.name || sc.id}`, {
  fixed: { sid: sc.id, cast: e.name }, values: { picture: "", ...e },
  fields: [...FIELDS.flatMap(([k, label]) => pair(k, label, e[k], e[`${k}_why`], e.before[k])),
    ...((e.pictures || []).length ? [{ key: "picture", kind: "select", options: [["", "The one in use everywhere"], ...e.pictures.map((p) => [p.id, titleOf(`library:${p.id}`) || p.about || p.id])],
      hint: "Another look of theirs for this scene alone: another dress, age or state. The scene's runs send it in place of the one in use; a run with a take in the cut stays as it is." }] : [])],
});

/** Who else is in the scene: one of the cast that no shot or line of it names. Their fields open next. */
function addPerson(ctx, sc, c) {
  const m = modal({ title: `Add someone to ${sc.name || sc.id}`, body: h("div", { class: "fm-dialog" },
    h("p", { class: "small muted" }, "The rest of this world's cast. Pick who is in the scene, then say what they wear, carry or suffer there."),
    h("div", { class: "row wrap" }, c.others.map((e) => button(e.name, { small: true, onClick: () => { m.close(); editPerson(ctx, sc, e); } })))) });
}

/** What a scene says, a line each, to read beside a prompt (the server's lines). where: a link to where it is edited. */
export function continuityLines(lines, where) {
  return h("div", { class: "ct-lines" },
    (lines || []).map((x) => h("div", { class: x.clash ? "warn" : "" }, x.who ? [h("strong", {}, x.who), " "] : null, x.text, x.clash ? " (clashes with an earlier scene)" : null)),
    lines && lines.length ? null : h("span", { class: "muted" }, "nothing said yet "),
    where);
}

/** The block under a scene's head. open: a Set the page keeps, so a redraw leaves the fold as it was. */
export function continuityBlock(ctx, sc, { open, film, hasText }) {
  const c = sc.continuity;
  if (!c) return null;
  const clash = new Set(c.clashes.map((x) => x.key));
  const said = c.time || c.new_day || c.scene_props || c.cast.some((e) => e.picture || FIELDS.some(([k]) => e[k]));
  const cell = (value, why, bad) => h("td", { class: bad ? "warn" : "" }, value || h("span", { class: "faint" }, "not said"), why ? h("div", { class: "small muted" }, `changes here: ${why}`) : null);
  const key = `continuity:${sc.id}`;
  const words = c.clashes.length ? `${c.clashes.length} ${c.clashes.length === 1 ? "clash" : "clashes"}` : said ? "no clash" : "nothing said yet";
  const mark = (el, name) => { el.dataset.key = `${key}:${name}`; return el; };
  return h("details", { class: "sb-fold ct", open: open.has(key), on: { toggle: (e) => open[e.currentTarget.open ? "add" : "delete"](key) } },
    h("summary", { dataset: { key: `fold:${key}` } }, "Continuity: ", h("span", { class: c.clashes.length ? "warn" : "muted" }, words)),
    c.clashes.map((x) => h("p", { class: "small warn ct-clash" }, `${x.text}.`)),
    h("div", { class: "row wrap small" }, h("span", { class: "muted" }, "Time of day"),
      h("span", { class: clash.has("time") ? "warn" : c.time ? "" : "faint" }, c.time || "not said"),
      c.new_day ? h("span", {}, "a new day") : null,
      c.time_why ? h("span", { class: "muted" }, `changes here: ${c.time_why}`) : null,
      mark(button(act("write"), { small: true, title: `Edit the time of day of ${sc.name || sc.id}`, onClick: () => editTime(ctx, sc, c) }), "time")),
    h("div", { class: "row wrap small" }, h("span", { class: "muted", title: "Nobody carries them" }, "Loose props"),
      h("span", { class: clash.has("scene_props") ? "warn" : c.scene_props ? "" : "faint" }, c.scene_props || "not said"),
      c.scene_props_why ? h("span", { class: "muted" }, `changes here: ${c.scene_props_why}`) : null,
      mark(button(act("write"), { small: true, title: `Edit the loose props in ${sc.name || sc.id}`, onClick: () => editProps(ctx, sc, c) }), "scene_props")),
    !c.cast.length ? null : h("div", { class: "ct-scroll" }, h("table", { class: "ct-table small" },
      h("thead", {}, h("tr", {}, ["", ...FIELDS.map(([, l]) => l), ""].map((x) => h("th", { attrs: { scope: "col" } }, x)))),
      h("tbody", {},
        c.cast.map((e) => h("tr", {}, h("th", { attrs: { scope: "row" } }, e.name, e.picture ? h("div", { class: "small muted" }, `as in ${titleOf(`library:${e.picture}`)}`) : null), FIELDS.map(([k]) => cell(e[k], e[`${k}_why`], clash.has(`${e.name}/${k}`))),
          h("td", {}, mark(button(act("write"), { small: true, title: `Edit the continuity of ${e.name}`, onClick: () => editPerson(ctx, sc, e) }), e.name))))))),
    c.cast.length ? null : h("p", { class: "small muted" }, c.others.length ? "No cast member is in this scene's shots or lines yet." : "This world has no cast member yet."),
    c.others.length ? h("div", { class: "row wrap" }, mark(button(act("add", "Add someone"), { small: true, title: `Add a cast member to the continuity of ${sc.name || sc.id}`, onClick: () => addPerson(ctx, sc, c) }), "add")) : null,
    !said && hasText ? h("div", { class: "row wrap" }, draftButton(ctx, "continuity-from-script", film, "Draft the film's continuity from the script")) : null);
}
