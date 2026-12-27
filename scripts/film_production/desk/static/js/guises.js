// barsheet: the looks of a character or a place (core/guises.py). Assets shows them on its page, each with its own pictures; the storyboard
// says which one each of them has in a scene. The first look is the thing as it is described: it is always there.

import { api } from "./api.js";
import { h, field, moreMenu } from "./ui.js";
import { act, face } from "./icons.js";
import { smallForm } from "./forms.js";
import { afterSave } from "./bar.js";
import { props, refList } from "./thing.js";
import { removeItem } from "./things.js";
import { fieldOf } from "./kinds.js";
import { KINDS } from "./schema.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const word = KINDS.guise.word;
const first = (x) => arr(x.guises)[0];
export const isFirst = (x) => !x.look || x.look.id === first(x).id;
/** The name of a look in the ledger: cast:Vera/g02. */
export const lookKey = (kind, x) => `${kind}:${x.name}/${x.look.id}`;

/** A character or a place as it is in one of its looks: with that look's pictures, and the look itself. */
export function inLook(x, gid, picture) {
  const look = arr(x.guises).find((g) => g.id === gid) || first(x);
  return !look || look === first(x) ? { ...x, look } : { ...x, look, pictures: look.pictures, in_use: look.in_use, wanted: look.wanted, [picture]: look.file };
}

function openLookAdd(ctx, kind, x, onAdded) {
  const name = h("input", { class: "input", type: "text", attrs: { maxlength: "80" } });
  const about = h("textarea", { class: "textarea", rows: 3 });
  smallForm({ title: `New look of ${x.name}`, body: [field(fieldOf("guise", "name").label, name), field(fieldOf("guise", "about").label, about, fieldOf("guise", "about").help)], first: name, needs: "It needs a name.", label: act("new", "Add the look"),
    send: async () => {
      const called = name.value.trim();
      const res = await api.set(ctx.project, { op: "guise.add", of: `${kind}:${x.name}`, name: called, ...(about.value.trim() ? { about: about.value.trim() } : {}) });
      afterSave(ctx, res, `${x.name} has the look ${called} now. Choose it for a scene on the storyboard.`);
      await onAdded();
    } });
}

/** The looks of `x`, the open one marked, and what the open one says when it is not the first. open(gid): shows another one. to(scene): its address. */
export function looksBlock(ctx, kind, x, { open, to }) {
  const its = arr(x.guises);
  const g = x.look;
  const row = (key, k, more = {}) => ({ key, of: "guise", kind: k, value: key === "name" ? g.name : g.about, body: (v) => ({ op: "guise.set", of: lookKey(kind, x), [key]: v }), ...more });
  const tab = (y) => h("button", { type: "button", class: "chip", dataset: { look: y.id }, attrs: { "aria-pressed": String(y === g) }, on: { click: () => open(y.id) } },
    y.file && y.file.exists && y.file.url ? h("img", { class: "look-thumb", src: y.file.url, alt: "" }) : null, y.name);
  return h("div", { class: "looks" }, h("h2", {}, KINDS.guise.plural),
    h("div", { class: "row wrap" }, its.map(tab),
      h("button", { type: "button", class: "chip", on: { click: () => openLookAdd(ctx, kind, x, async () => { await ctx.refreshAll(); open(null); }) } }, face(act("add", `Add ${word.toLowerCase()}`))),
      isFirst(x) ? null : moreMenu(g.name, [removeItem(ctx, word.toLowerCase(), g.name, { op: "guise.remove", of: lookKey(kind, x) }, null, " A scene that had it has the first one.")])),
    isFirst(x) ? null : props(ctx, lookKey(kind, x), [row("name", "text"), row("about", "area"),
      { key: "scenes", label: KINDS.scene.plural, node: h("div", { class: "row wrap props-say" }, arr(g.scenes).length ? refList(g.scenes.map((s) => `scene:${s}`), (k) => to(k.slice(6))) : h("span", { class: "muted" }, "No scene has it yet. Choose it on a scene's page.")) }]));
}

/** On a scene's page: a row for each one in it that has more than one look, with which it has there. */
export const sceneLooks = (sc) => arr(sc.looks).filter((x) => arr(x.looks).length > 1).map((x) => ({ key: `look:${x.kind}:${x.name}`, label: `${x.name}'s look`, kind: "select", value: x.look,
  options: x.looks.map((g) => [g.id, g.name]), said: "The runs of this scene send the picture of this look.", body: (v) => ({ op: "guise.wear", sid: sc.id, look: `${x.kind}:${x.name}/${v}` }) }));
