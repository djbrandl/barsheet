// barsheet: a scene's continuity on the Storyboard: its time of day and, for each cast member in it, wardrobe, props and
// injuries, held against the film's earlier scenes by the ledger. A contradiction names both scenes; the director corrects a
// value or says why it changes there.

import { h, button, modal } from "./ui.js";
import { fieldForm, ramifyToggle, withDialogRamify } from "./form.js";
import { draftButton } from "./routines.js";

const FIELDS = [["wardrobe", "Wardrobe"], ["props", "Props"], ["injuries", "Injuries"]];
const earlier = (b) => (b ? `Before this, in ${b.scene} (${b.name}): ${b.value}.` : "No earlier scene says.");

/** The two controls of one thing: its value, and why it changes here once an earlier scene says something of it. */
function pair(key, label, value, why, before, extra = {}) {
  return [
    { key, label, kind: "text", hint: earlier(before), ...extra },
    ...(before || why ? [{ key: `${key}_why`, label: `${label}: why it changes here`, kind: "text", hint: "A few words, when the change is meant. It is then no contradiction." }] : []),
  ];
}

function edit(ctx, title, form) {
  const ramify = ramifyToggle();
  const body = h("div", { class: "fm-dialog" });
  const m = modal({ title, body, wide: true, foot: [ramify.el] });
  withDialogRamify(ramify, () => body.appendChild(fieldForm({ project: ctx.project, op: "continuity.set", ...form, onSaved: () => { m.close(); ctx.refreshAll().catch(() => {}); } }).el));
  const first = body.querySelector("input:not([type=checkbox]), select");
  if (first) first.focus();
}

const editTime = (ctx, sc, c) => edit(ctx, `Time of day: ${sc.name || sc.id}`, {
  fixed: { sid: sc.id }, values: { time: c.time, time_why: c.time_why },
  fields: pair("time", "Time of day", c.time, c.time_why, c.before, { kind: "select", options: [["", "(not said)"], ...c.times.map((t) => [t, t])] }),
});

const editPerson = (ctx, sc, e) => edit(ctx, `${e.name} in ${sc.name || sc.id}`, {
  fixed: { sid: sc.id, cast: e.name }, values: e,
  fields: FIELDS.flatMap(([k, label]) => pair(k, label, e[k], e[`${k}_why`], e.before[k])),
});

/** The block under a scene's head. open: a Set the page keeps, so a redraw leaves the fold as it was. */
export function continuityBlock(ctx, sc, { open, film, hasText }) {
  const c = sc.continuity;
  if (!c) return null;
  const clash = new Set(c.clashes.map((x) => x.key));
  const said = c.time || c.cast.some((e) => FIELDS.some(([k]) => e[k]));
  const cell = (value, why, bad) => h("td", { class: bad ? "amber" : "" }, value || h("span", { class: "faint" }, "not said"), why ? h("div", { class: "small muted" }, `changes here: ${why}`) : null);
  const key = `continuity:${sc.id}`;
  const words = c.clashes.length ? `${c.clashes.length} ${c.clashes.length === 1 ? "contradiction" : "contradictions"}` : said ? "no contradiction" : "nothing said yet";
  const act = (el, name) => { el.dataset.key = `${key}:${name}`; return el; };
  return h("details", { class: "sb-fold ct", open: open.has(key), on: { toggle: (e) => open[e.currentTarget.open ? "add" : "delete"](key) } },
    h("summary", { dataset: { key: `fold:${key}` } }, "Continuity: ", h("span", { class: c.clashes.length ? "amber" : "muted" }, words)),
    c.clashes.map((x) => h("p", { class: "small amber ct-clash" }, `${x.text}.`)),
    h("div", { class: "row wrap small" }, h("span", { class: "muted" }, "Time of day"),
      h("span", { class: clash.has("time") ? "amber" : c.time ? "" : "faint" }, c.time || "not said"),
      c.time_why ? h("span", { class: "muted" }, `changes here: ${c.time_why}`) : null,
      act(button("Edit", { small: true, title: `Edit the time of day of ${sc.name || sc.id}`, onClick: () => editTime(ctx, sc, c) }), "time")),
    !c.cast.length ? null : h("div", { class: "ct-scroll" }, h("table", { class: "ct-table small" },
      h("thead", {}, h("tr", {}, ["", ...FIELDS.map(([, l]) => l), ""].map((x) => h("th", { attrs: { scope: "col" } }, x)))),
      h("tbody", {},
        c.cast.map((e) => h("tr", {}, h("th", { attrs: { scope: "row" } }, e.name), FIELDS.map(([k]) => cell(e[k], e[`${k}_why`], clash.has(`${e.name}/${k}`))),
          h("td", {}, act(button("Edit", { small: true, title: `Edit the continuity of ${e.name}`, onClick: () => editPerson(ctx, sc, e) }), e.name))))))),
    c.cast.length ? null : h("p", { class: "small muted" }, "No cast member is in this scene's shots or lines yet."),
    !said && hasText ? h("div", { class: "row wrap" }, draftButton(ctx, "continuity-from-script", film, "Draft the film's continuity from the script")) : null);
}
