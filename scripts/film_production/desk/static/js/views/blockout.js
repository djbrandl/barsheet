// barsheet: 3D Blockout. One scene as blocks and cameras, laid out by hand over its shots and its song. The canvas is a page of its own
// (scripts/blockout), run beside the desk and shown in a frame. What the ledger holds stays the desk's: a shot's length that is dragged there
// comes back here as a message and is saved as anywhere else, with Undo, and so is a 3D model file added there, which goes into the
// library. Export makes the scene the next version of its blockout.

import { h, add as addTo, clear, button, modal, spinner, toast, errorText, openFile } from "../ui.js";
import { act, face } from "../icons.js";
import { api } from "../api.js";
import { titleOf, nameOf } from "../names.js";
import { setBar, afterSave, undo, carryNote } from "../bar.js";
import { placeIn } from "../place.js";
import { stepHref } from "../nav.js";
import { versionMenu } from "../verdicts.js";
import { openJobAdd, openSceneAdd } from "../forms.js";
import { openClipFilm } from "../clipfilm.js";
import { addShot } from "../newshot.js";
import { newTakeFrom } from "../things.js";
import { openClipLayout } from "../cliplayout.js";
import { besideView, besideHref } from "./beside.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, scene, D, frame, at, asking, again, beside: the view of the video beside its clip, when that is open}
const making = new Set(); // the scenes whose video is being made: a scene opened meanwhile has its own Export

const sceneOf = (ctx) => arr(ctx.params)[0] || placeIn(ctx.project, ctx.film).scene || (arr(ctx.data && ctx.data.scenes)[0] || {}).id || null;
const keyOf = (L) => `${L.ctx.project}/${L.scene}`;
const originOf = (url) => new URL(url).origin;

/** The scene read again, and its canvas in step with the shots. One read at a time; one more after it when something moved meanwhile. */
async function look(L) {
  if (L.asking) return void (L.again = true);
  L.asking = true;
  const scene = L.scene;
  try {
    const D = await api.blockout3d(L.ctx.project, scene);
    if (live === L && L.scene === scene) { L.D = D; draw(L); }
  } catch (e) {
    if (live === L && L.scene === scene) { L.D = { ...(L.D || {}), url: null, why: errorText(e) }; draw(L); }
  } finally {
    L.asking = false;
    if (live === L && L.again) { L.again = false; look(L); }
  }
}

function draw(L) {
  if (L.beside) return;
  const { D } = L;
  if (!D.url) {
    L.frame = L.at = null;
    clear(L.el).appendChild(h("div", { class: "bo" }, h("div", { class: "bo-why" }, h("p", {}, D.why),
      h("div", { class: "row wrap" }, D.shots || !D.scene ? null : button(act("add_shot"), { small: true, kind: "primary", onClick: () => newShot(L) }), button(act("refresh", "Try Again"), { small: true, onClick: () => look(L) }),
        D.shots ? h("a", { class: "btn small ghost", href: "#/health" }, "Tools and Keys") : h("a", { class: "btn small ghost", href: stepHref(L.ctx.project, L.ctx.film, "storyboard", L.scene) }, "Open Storyboard")))));
  } else {
    if (L.at !== D.url) { // a frame that shows it already stays as it is: nothing in it is loaded again
      L.at = D.url;
      L.shot = L.ctx.place.shot; // the canvas opens on the shot that was chosen, not on the one it had open last
      L.frame = h("iframe", { src: `${D.url}?desk=${encodeURIComponent(location.origin)}`, attrs: { "aria-label": `${titleOf(`scene:${L.scene}`)} in 3D`, allow: "autoplay" } });
      L.left = h("div", { class: "bo-left small" });
      clear(L.el).appendChild(h("div", { class: "bo" }, L.left, L.frame));
    }
    L.left.hidden = !arr(D.left).length;
    L.left.textContent = arr(D.left).length ? `Not here, because no length is set: ${D.left.map((id) => nameOf(`shot:${id}`)).join(", ")}.` : "";
  }
  bar(L);
}

function bar(L) {
  if (L.beside) return;
  const { D } = L;
  const b = D.blockout;
  const busy = making.has(keyOf(L));
  const state = busy ? h("span", {}, spinner(), " Making the video. Stay on this page until it is done.")
    : b ? h("span", {}, "Blockout ", versionMenu(L.ctx.project, { scope: L.scene, kind: "blockout", what: "the blockout" }, b, () => L.ctx.refreshAll())) : "No blockout yet.";
  setBar({
    state, what: "the blockout", of: L.scene,
    main: D.url ? { label: act("export_blockout"), key: "export", disabled: busy, title: "The scene as it stands becomes the next version of its blockout", onClick: () => make(L) } : null,
    others: [
      ...(D.url ? [{ label: act("add_shot"), key: "shot", disabled: busy, title: "After the shot that is open here", onClick: () => newShot(L) }] : []),
      ...(D.url ? [{ label: act("from_clip"), key: "clip", disabled: busy, title: "The set, the people and the cameras of a video, put into this scene as blocks", onClick: () => fromClip(L) }] : []),
      ...(b ? [
      ...(D.watch && D.watch.exists ? [{ label: act("watch"), key: "watch", title: `Plays ${b.v}`, onClick: () => openFile(D.watch, L.ctx.project) }] : []),
      { label: act("beside_clip"), key: "beside", title: `${b.v} beside the clip it was laid out from, with your notes at their moments`, href: besideHref(L.ctx, L.scene) },
      { label: act("guide_take"), key: "attach", title: `A take gets the stretch of ${b.v} that its shots are, as its guide clip`, onClick: () => attach(L) },
      ] : []),
    ],
  });
}

/** A shot more, built here: after the one that is open, or the scene's first. */
const newShot = (L) => addShot(L.ctx, { id: L.scene, shots: [] }, L.D.shots && L.open ? { after: L.open } : {}, null, (id) => {
  if (live !== L) return;
  if (L.at) L.frame.contentWindow.postMessage({ type: "blockout3d:show", shot: id }, originOf(L.at)); // it opens once the scene has it
  else L.ctx.chose(id);
  look(L);
});

/** A film without a scene can begin here. */
const nothing = (L) => h("div", { class: "bo" }, h("div", { class: "bo-why" }, h("p", {}, "This film has no scene yet. A blockout is one scene's, with a camera for each of its shots."),
  h("div", { class: "row wrap" }, button(act("add_scene"), { kind: "primary", onClick: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(stepHref(L.ctx.project, L.ctx.film, "blockout", sid))) }),
    button(act("start_from_video"), { onClick: () => openClipFilm(L.ctx).catch((e) => toast(errorText(e), "error")) }))));

async function make(L) {
  const { ctx, scene } = L, key = keyOf(L);
  if (making.has(key)) return;
  making.add(key);
  bar(L);
  try {
    const res = await api.blockout3dExport(ctx.project, scene);
    if (live === L && L.scene === scene) Object.assign(L.D, { blockout: res.blockout, watch: res.watch, takes: res.takes });
    const boxes = arr(res.boxes);
    afterSave(ctx, res, `Blockout ${res.blockout.v} is made.${boxes.length ? ` Drawn as a plain box, because its file could not be read: ${boxes.join(", ")}.` : ""}`);
    ctx.refreshAll().catch(() => {});
  } catch (e) {
    toast(errorText(e), "error");
  } finally {
    making.delete(key);
    if (live && live.D && keyOf(live) === key) bar(live);
  }
}

const fromClip = (L) => openClipLayout(L.ctx, { scene: L.scene, laid: L.D.laid, clip: L.D.from_clip, onDone: async (res) => {
  if (live !== L) return;
  await look(L);
  if (res && live === L && L.frame) L.frame.contentWindow.postMessage({ type: "blockout3d:show", shot: res.cameras[0].shot }, originOf(L.at));
} }).catch((e) => toast(errorText(e), "error"));

/** Which take gets its stretch of the blockout in use. One that has a prompt or versions keeps its clip: a new take is made from it. */
function attach(L) {
  const { ctx, scene } = L;
  const v = L.D.blockout.v;
  const takes = arr(L.D.takes);
  let chosen = (takes.find((t) => !t.why && t.has !== v) || {}).id || null;
  const anew = () => takes.some((t) => t.id === chosen && t.anew);
  let busy = false; // the clip takes a moment to cut, and a second press would make a second take
  const save = async (close) => {
    if (!chosen || busy) return;
    if (anew()) {
      busy = m.buttons[0].disabled = true;
      if (await newTakeFrom(ctx, scene, chosen, v)) close();
      busy = m.buttons[0].disabled = false;
      return;
    }
    try {
      const res = await api.set(ctx.project, { op: "job.guide", scene, id: chosen });
      close();
      afterSave(ctx, res, `${titleOf(`job:${chosen}`)} has its clip of ${v}.`, { acts: [h("a", { class: "btn small", href: stepHref(ctx.project, ctx.film, "shoot", chosen) }, face(act("open_take")))] });
      ctx.refreshAll().catch(() => {});
    } catch (e) {
      toast(errorText(e), "error");
    }
  };
  const m = modal({
    title: "Attach to a Take",
    body: [h("p", { class: "small muted" }, takes.length ? `The take gets the stretch of ${v} that its shots are.` : "This scene has no take yet."),
      h("div", { class: "bo-takes" }, takes.map((t) => h("label", { class: "bo-take" },
        h("input", { type: "radio", name: "bo-take", value: t.id, checked: t.id === chosen, disabled: Boolean(t.why && !t.anew), on: { change: () => { chosen = t.id; m.buttons[0].disabled = false; addTo(clear(m.buttons[0]), face(act(anew() ? "new_take_from" : "attach"))); } } }),
        h("span", {}, titleOf(`job:${t.id}`)),
        t.why || t.has ? h("span", { class: "small muted" }, [t.has ? `Has its clip of ${t.has}.` : "", t.why || ""].filter(Boolean).join(" ")) : null)))],
    actions: [{ label: act("attach"), kind: "primary", onClick: save }, { label: act("add_take"), onClick: (close) => { close(); add(L); } }, { label: act("cancel"), kind: "ghost" }],
  });
  m.buttons[0].disabled = !chosen;
}

/** A new take of this scene that has its clip before anyone writes its prompt: a prompt is written for the clip it has. */
function add(L) {
  const { ctx, scene } = L;
  openJobAdd(ctx, scene, (jid) => { carryNote(); ctx.navigate(stepHref(ctx.project, ctx.film, "shoot", jid)); }, undefined, async (jid) => {
    try {
      return await api.set(ctx.project, { op: "job.guide", scene, id: jid });
    } catch (e) {
      toast(`The take has no clip of the blockout, and its prompt is not written: ${errorText(e)}`, "error");
      return null;
    }
  });
}

// ----------------------------------------------------------------------------- what the canvas asks for
async function heard(e) {
  const L = live;
  if (!L || !L.at || !L.frame || e.source !== L.frame.contentWindow || e.origin !== originOf(L.at)) return;
  const { type, shot, seconds, n, looking, file, put } = e.data || {};
  const say = (what) => { if (live === L && L.frame) L.frame.contentWindow.postMessage(what, originOf(L.at)); };
  const { ctx, scene } = L;
  if (type === "blockout3d:length" && typeof shot === "string" && Number.isFinite(seconds) && seconds > 0) {
    try {
      const res = await api.set(ctx.project, { op: "shot.set", scene, id: shot, length: Math.round(seconds * 1000) / 1000 });
      if (live === L && L.scene === scene) await look(L); // the scene has followed before Undo is told of it
      say({ type: "blockout3d:saved", n: res.change ? res.change.n : null });
      afterSave(ctx, res, `${titleOf(`shot:${shot}`)} has its new length.`);
      ctx.refreshAll().catch(() => {});
    } catch (err) {
      say({ type: "blockout3d:refused", why: errorText(err) });
      if (live === L) look(L);
    }
  }
  if (type === "blockout3d:model" && put && typeof put === "object") await addModel(L, file, put);
  if (type === "blockout3d:looking" && looking && typeof looking === "object") {
    if (L.shot && L.shot !== looking.ledger_shot) say({ type: "blockout3d:show", shot: L.shot });
    else ctx.chose(looking.ledger_shot);
    L.shot = null;
    L.open = looking.ledger_shot;
    focusOn(L, looking);
  }
  if (type === "blockout3d:undo" && Number.isInteger(n)) await undo(ctx, n);
}

/** A 3D model file from the canvas, into the library. The canvas that sent it is answered once it has been told to follow. */
async function addModel(L, file, put) {
  const { ctx, scene, frame } = L;
  const here = () => live === L && L.scene === scene && L.frame === frame;
  const say = (what) => { if (here()) frame.contentWindow.postMessage(what, originOf(L.at)); };
  if (!(file instanceof File) || !/\.glb$/i.test(file.name)) return say({ type: "blockout3d:refused", model: true, why: "Only a .glb file can be a 3D model." });
  try {
    const up = await api.uploadBeside(ctx.project, file);
    const res = await api.set(ctx.project, { op: "ref.add", file: up.file.path, tags: ["reference"], about: `3D model: ${file.name.replace(/\.glb$/i, "")}` });
    if (here()) await look(L);
    say({ type: "blockout3d:model", file: `${String(res.change.item).split(":")[1].toLowerCase()}.glb`, put });
    afterSave(ctx, res, `${file.name} is in the library.`);
    ctx.refreshAll().catch(() => {});
  } catch (err) {
    say({ type: "blockout3d:refused", model: true, why: errorText(err) });
  }
}

/** What a message asked from here is about: the scene, and what they look at in it (app/desk.js), which goes with the message. */
function focusOn(L, looking = null) {
  L.ctx.setFocus({ view: "blockout", label: `${titleOf(`scene:${L.scene}`)} in 3D`, thread: `scene:${L.scene}`, blockout3d: { ...looking, scene: L.scene },
    with: looking ? `${looking.selected_name ? `${looking.selected_name}, in ` : ""}${looking.shot_name} at ${Number(looking.time).toFixed(1)} s` : "" });
}

function stand(L, ctx) {
  L.ctx = ctx;
  const scene = sceneOf(ctx), beside = arr(ctx.params)[1] === "beside";
  if (L.beside && (!beside || scene !== L.scene)) { L.beside.destroy(); L.beside = null; L.scene = null; }
  L.el.classList.toggle("framed", !beside);
  if (!scene) return void (setBar(null), clear(L.el).appendChild(nothing(L)));
  if (beside && !L.beside) {
    Object.assign(L, { scene, D: null, frame: null, at: null, beside: besideView(ctx, scene) });
    setBar(null);
    clear(L.el).appendChild(L.beside.el);
    focusOn(L);
  }
  if (beside) return void L.beside.update(ctx);
  if (scene !== L.scene) {
    Object.assign(L, { scene, D: null, frame: null, at: null, open: null });
    setBar(null);
    clear(L.el).appendChild(h("div", { class: "bo" }, h("div", { class: "bo-why" }, h("p", {}, spinner(), " Opening the scene in 3D..."))));
    focusOn(L);
  }
  look(L);
}

export default {
  mount(el, ctx) {
    live = { el, ctx, scene: null, D: null, frame: null, at: null };
    addEventListener("message", heard);
    stand(live, ctx);
  },
  update(ctx) {
    if (live) stand(live, ctx);
  },
  unmount() {
    removeEventListener("message", heard);
    if (live && live.beside) live.beside.destroy();
    if (live) live.el.classList.remove("framed");
    live = null;
  },
};
