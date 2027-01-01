// barsheet: the cuts of a film on the Cut step, and the step's bar: the video of the film, its preview and its edit list (views/cut.js).

import { api } from "./api.js";
import { needHref } from "./nav.js";
import { refusalView } from "./form.js";
import { h, add, clear, fmt, button, field, spinner, toast, attempt, modal, errorText, Told } from "./ui.js";
import { act, face } from "./icons.js";
import { activityItem } from "./activity.js";
import { setBar, press, afterSave, note } from "./bar.js";
import { pageForm, formPresses, unsavedOf } from "./views/film.js";
import { smallForm } from "./forms.js";
import { redraw, props, shownFields } from "./thing.js";
import { fieldOf } from "./kinds.js";
import { titleOf, say } from "./names.js";
import { T, afterWrite, addNote } from "./views/cut.js";
import { enc, str, objs, round } from "./cutdata.js";
import { silence, pause } from "./cutplay.js";
import { select, chosen, shotName, soundForm, unsavedWhy } from "./cutfacts.js";

export const inUse = (mine) => (mine.D ? mine.D.cuts.find((c) => c.inUse) : null) || null;
export const cutKey = (mine, c) => `cut:${mine.film}/${c.id}`;
const cutForm = (mine, c) => pageForm(mine.ctx, cutKey(mine, c), "Saved.");
const upTo = (most, what) => (v) => { if (v.length > most) throw new Error(`${what} has at most ${most} characters.`); return v; };

/** The cut in use, which this page shows and Save Film saves. Another one is chosen from the film's and used at once; its name and its
    note are its form. */
export function renderCuts(mine) {
  const { cuts } = mine.D;
  const now = inUse(mine);
  const waits = cuts.filter((c) => c !== now && unsavedOf(mine.project, cutKey(mine, c)).includes(cutKey(mine, c))).map((c) => c.id);
  redraw(mine.els.cuts, [mine.D.scene.id, cuts, waits], () => {
    if (!now) return h("p", { class: "muted" }, "This scene is in no film, so no cut of a film holds it.");
    const list = h("select", { class: "f", dataset: { key: "cut-in-use" }, attrs: { "aria-label": fieldOf("cut", "in_use").label }, on: { change: () => useCut(mine, list.value) } }, cuts.map((c) => h("option", { value: c.id }, waits.includes(c.id) ? `${c.name} (changed, not saved)` : c.name)));
    list.value = now.id;
    const row = (key, kind, value, more) => ({ key, kind, value, body: (v) => ({ op: "cut.set", fid: mine.film, id: now.id, [key]: v }), ...more });
    return [h("h2", {}, "The film's cut"), props(mine.ctx, cutKey(mine, now), [{ key: "in_use", node: list },
      row("name", "text", now.own ? now.name : "", { placeholder: now.name, parse: upTo(80, "A name") }), row("note", "area", now.note, { parse: upTo(500, "A note") })], cutForm(mine, now).F)];
  });
}

/** A new cut is a copy of the one in use, and the one in use from then on. */
function addCut(mine, now) {
  const { project } = mine;
  const name = h("input", { class: "input", type: "text", maxLength: 80, value: `${now.name.slice(0, 74)}, copy` });
  smallForm({ title: act("add_cut").words, first: name, needs: "Give the cut a name.", label: act("add_cut"), body: [
    h("p", { class: "small muted" }, `A copy of ${now.name}. It is the one in use from then on; this one stays as it is.`), field(fieldOf("cut", "name").label, name)], send: async () => {
    mine.trim.flush();
    const res = await api.set(project, { op: "cut.new", fid: mine.film, name: name.value.trim() });
    afterSave(mine.ctx, { ...res, caused: [] }, "A copy of the cut is in use now. The one before stays as it is.", { after: () => afterWrite(mine, project) });
    if (T === mine) mine.selected = null;
    await afterWrite(mine, project);
  } });
}

async function cutOp(mine, body, said) {
  mine.trim.flush();
  const res = await attempt(() => api.set(mine.project, { ...(body.sid ? {} : { fid: mine.film }), ...body }));
  if (!res) return void (T === mine && mine.D && (mine.els.cuts.dataset.sig = "", renderCuts(mine))); // the list says again which one is in use
  afterSave(mine.ctx, { ...res, caused: [] }, said, { after: () => afterWrite(mine, mine.project) });
  if (T === mine) mine.selected = null;
  await afterWrite(mine, mine.project);
}

const useCut = (mine, id) => cutOp(mine, { op: "cut.use", id }, `${mine.D.cuts.find((c) => c.id === id).name} is in use now.`);

/** Ask AI about the scene's cut: the form of the cut in use, what is pressed on the lanes, and what the page says of it. */
function askCut(mine) {
  const { D } = mine;
  if (!D) return mine.ctx.askAi(`film:${mine.film}`, "The cut of the film", { title: "this film's cut" });
  const now = chosen(mine);
  const c = inUse(mine);
  const stated = (label, value) => ({ key: label, label, value, saved: value, changed: false });
  const name = !now ? "Nothing" : now.kind === "audio" ? now.x.label || "A sound" : now.kind === "shot" ? shotName(D, now.x) : titleOf(now.x.take ? `take:${now.id}/${now.x.take.n}` : `job:${now.id}`);
  return mine.ctx.askAi(`timeline:${D.scene.id}`, `The cut of ${titleOf(`scene:${D.scene.id}`)}`, { title: "this scene's cut", fields: [
    ...(c ? [stated(fieldOf("cut", "in_use").label, c.name), ...cutForm(mine, c).F.fields()] : []), stated("Pressed on the lanes", name),
    ...(!now ? [] : now.kind === "audio" ? soundForm(mine, now.x).F.fields() : shownFields(mine.els.facts))] });
}

/** The bar is the cut's, whatever is chosen on the lanes: the same presses, each off with the reason while it cannot act. */
export function renderBar(mine) {
  if (T !== mine) return;
  const { D } = mine;
  const c = inUse(mine);
  const f = objs((mine.ctx.data || {}).films).find((x) => x.id === mine.film) || {};
  const done = !!f.finish && f.finish.state === "passed";
  const picked = !!D && D.scenes.length > 0 && D.cut.some((p) => p.take);
  const no = !D ? "This film has no scene yet." : !c ? "This scene is in no film." : "";
  const x = c && cutForm(mine, c);
  const waits = mine.unsaved = unsavedWhy(mine);
  const off = (why, title = "") => ({ disabled: Boolean(why), title: why || title });
  const finish = async () => {
    const res = await attempt(() => api.set(mine.project, { op: "gate.finish", fid: mine.film, state: done ? "pending" : "pass" }));
    if (!res) return;
    afterSave(mine.ctx, res, done ? "The film is open again." : "The film is finished.", { after: () => mine.ctx.refreshAll() });
    await mine.ctx.refreshAll().catch(() => {});
  };
  const next = (mine.ctx.data || {}).next;
  const at = D ? D.scenes.findIndex((s) => s.id === D.scene.id) + 1 : 0;
  const where = D && D.parked ? "Parked, not in the film" : `Scene ${at} of ${D ? D.scenes.length : 0}`;
  const state = done ? `The film is finished${f.finish.date ? `, ${fmt.date(f.finish.date)}` : ""}.` : !D ? no
    : `${where}, ${round(D.length, 1)} s${picked ? "" : D.newest.some((p) => p.take) ? ". Its newest version plays; none is marked final yet" : ", no version yet"}.`;
  const making = { film: "The film is being made.", preview: "The quick preview is being made." }[mine.making] || "";
  const preview = press({ label: act("start", "Render Quick Preview"), ...off(making || no || waits, "One small video of the whole cut, 480 lines, made on this PC: a shot with no video shows its picture, and each recorded line is heard. The saved film stays as it is"), onClick: () => renderPreview(mine) });
  if (mine.making === "preview") add(preview, spinner());
  setBar({
    ask: () => askCut(mine), what: "the cut",
    state: [making ? [spinner(), ` ${making} `, button(act("stop"), { small: true, disabled: mine.stopping, title: "Ends it and leaves nothing of it. One made before stays.", onClick: () => stopFilm(mine) }), " "] : null, state, !done && next && next.act !== "finish" ? [" Next: ", h("a", { href: needHref(mine.project, mine.film, next) }, `${next.words}.`)] : null],
    others: [...(x ? formPresses(x, "update_cut") : [press({ label: act("update_cut"), key: "update", ...off(no) }, true), { label: act("cancel"), key: "cancel", ...off(no) }]),
      { label: act("add_cut"), ...off(no, "A copy of this one. This one stays as it is."), onClick: () => addCut(mine, c) },
      { label: act("add_sound"), ...off(D ? "" : no, "A song, a voice line or a sound from a file of yours"), onClick: () => { if (mine.selected) select(mine, mine.selected); mine.els.pickSound.click(); } },
      { label: act("save_film"), ...off(making || no || (picked ? "" : "No version is in the cut of this scene yet.") || waits, "Every scene with its sound as one video, made on this PC, with captions if you want them"), onClick: () => askFilm(mine) },
      preview,
      { label: act("watch", "Play Quick Preview"), ...off(mine.preview ? "" : "No quick preview is made yet.", "The one made last"), onClick: () => playPreview(mine) },
      { label: act(done ? "reopen" : "finish"), key: "finish", ...off(done ? "" : no || waits), onClick: finish },
      { label: act("delete_cut"), ...off(no || (D.cuts.length > 1 ? "" : "It is the film's only cut."), "Its versions stay."), onClick: () => cutOp(mine, { op: "cut.remove", id: c.id }, `${c.name} is deleted. Its versions stay.`) }],
    more: [[act("note_moment"), () => addNote(mine), D ? "" : no], [act("save_edit_list"), () => saveEditList(mine), D ? waits : no], mine.watch && D ? mine.watch.item : null,
      ...(c ? [{ head: c.name }, activityItem(mine.ctx, cutKey(mine, c), c.name)] : []),
      ...(D ? [{ head: titleOf(`scene:${D.scene.id}`) },
        [act(D.parked ? "unpark_scene" : "park_scene"), () => cutOp(mine, { op: "scene.park", sid: D.scene.id, on: !D.parked }, D.parked ? "It is back in the film." : "Parked. It is kept, and not in the film."), D ? waits : no],
        activityItem(mine.ctx, `timeline:${D.scene.id}`, `the cut of ${titleOf(`scene:${D.scene.id}`)}`)] : [])],
  });
}

/** What is said of a file that is made, under The whole film. */
function sayMade(mine, ...x) {
  const out = mine.els.editList;
  add(clear(out), x);
  out.scrollIntoView({ block: "nearest" });
}

/** Starts the film or its quick preview (or follows one that is being made: r, how it stands) to its end: how it then stands, or null when it
    was stopped or failed, which is said. */
async function madeFile(mine, preview, r = null, captions = false) {
  mine.making = preview ? "preview" : "film";
  renderBar(mine);
  try {
    r = r || await api.makeFilmFile(mine.project, mine.film, preview, captions);
    const before = r.state === "making" ? r.made : undefined; // the one made last, which a Stop leaves
    while (r.state === "making") {
      await new Promise((go) => { setTimeout(go, 1000); });
      r = await api.filmFile(mine.project, mine.film, preview);
    }
    if (r.state === "failed") throw new Told(r.said);
    if (r.state !== "ready" || r.made === before) {
      sayMade(mine, h("p", {}, "Stopped. Nothing of it is left."));
      r = null;
    }
  } catch (e) {
    sayMade(mine, h("p", { class: "red", attrs: { role: "alert" } }, errorText(e)));
    r = null;
  }
  mine.making = "";
  if (T === mine) renderBar(mine);
  return r;
}

async function stopFilm(mine) {
  const preview = mine.making === "preview";
  mine.stopping = true;
  renderBar(mine);
  await attempt(() => api.stopFilmFile(mine.project, mine.film, preview));
  mine.stopping = false;
  renderBar(mine);
}

/** How the quick preview stands when the page opens; what is being made of this film since before is followed. */
export async function findPreview(mine) {
  const r = await api.filmFile(mine.project, mine.film, true).catch(() => null);
  if (T !== mine || !r || mine.making) return;
  mine.preview = Boolean(r.file);
  mine.captions = r.captions === true;
  if (!r.making) return void renderBar(mine);
  const small = r.making === "preview";
  const made = await madeFile(mine, small, small ? r : await api.filmFile(mine.project, mine.film).catch(() => null) || r);
  if (made && T === mine) madeAlready(mine, small, made);
}

function madeAlready(mine, preview, r) {
  if (preview) {
    mine.preview = true;
    renderBar(mine);
    return void sayMade(mine, h("p", {}, h("b", {}, "The quick preview is ready. "), `${fmt.tc(r.length_s)}. `, button(act("watch", "Play Quick Preview"), { small: true, onClick: () => playPreview(mine) })), leftOut(r));
  }
  sayMade(mine, h("p", {}, h("b", {}, "The film is made. "), `${fmt.tc(r.length_s)}. It is in the world's folder. `, h("a", { class: "btn small", href: r.file.url, target: "_blank" }, face(act("watch", "Watch It")))), leftOut(r));
}

const leftOut = (r) => (texts(r.left_out).length ? h("ul", { class: "muted" }, texts(r.left_out).map((x) => h("li", {}, say(x)))) : null);

/** The whole cut as one small video, to judge its timing by: made on this PC, and played over the page. */
async function renderPreview(mine) {
  if (mine.selected) select(mine, mine.selected);
  sayMade(mine, h("p", {}, spinner(), " Making the quick preview. You can go on working."));
  const r = await madeFile(mine, true);
  if (!r) return;
  if (T === mine) madeAlready(mine, true, r);
  else note("The quick preview is ready. Play it on the Cut page.");
}

async function playPreview(mine) {
  pause(mine);
  const r = await attempt(() => api.filmFile(mine.project, mine.film, true));
  if (T !== mine || !r) return;
  if (!r.file) return void toast("The quick preview is not there any more. Render it again.", "error");
  const film = h("video", { class: "tl-preview", controls: true, autoplay: true, src: `${r.file.url}?made=${enc(str(r.made))}` });
  modal({ title: "Quick Preview", wide: true, onClose: () => silence(film), body: h("div", { class: "col" }, film,
    h("p", { class: "muted" }, `Made ${fmt.datetime(r.made)}, ${fmt.tc(r.length_s)}.`), r.changed ? h("p", { class: "warn" }, "The cut changed since this was made.") : null, leftOut(r)) });
}

/** Save Film asks whether the lines are written in the picture, as the film saved last had it. */
function askFilm(mine) {
  const captions = h("input", { type: "checkbox", checked: mine.captions === true, dataset: { key: "captions" } });
  modal({ title: act("save_film").words, body: [h("label", { class: "row" }, captions, " Captions"),
    h("p", { class: "small muted" }, "Each spoken line is written low in the picture while it is said.")],
  actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save_film"), kind: "primary", onClick: (close) => { close(); saveFilm(mine, captions.checked); } }] });
}

/** The whole film as one video: made on this PC, then the browser saves it, and it can be watched here. */
async function saveFilm(mine, captions) {
  const said = (...x) => sayMade(mine, ...x);
  if (mine.selected) select(mine, mine.selected);
  said(h("p", {}, spinner(), " Making the film. You can go on working; it is saved when it is done."));
  const r = await madeFile(mine, false, null, captions);
  if (r) {
    mine.captions = captions;
    const a = h("a", { href: r.file.url, download: r.name });
    document.body.appendChild(a);
    a.click();
    a.remove();
    if (T !== mine) return void note(`${r.name} is saved.`);
    said(h("p", {}, h("b", {}, `${r.name} is saved. `), `${fmt.tc(r.length_s)}, with its sound${captions ? " and captions" : ""}. It is in your downloads, and in the world's folder. `, h("a", { class: "btn small", href: r.file.url, target: "_blank" }, face(act("watch", "Watch It")))),
      leftOut(r));
  }
}

/** The film's cut as an edit list: saved by the browser as a file, and what it holds and leaves out said beside the picture. */
async function saveEditList(mine) {
  const out = mine.els.editList;
  if (mine.selected) select(mine, mine.selected);
  add(clear(out), spinner());
  let r = null;
  try {
    r = await api.editList(mine.project, mine.film);
  } catch (e) {
    add(clear(out), refusalView(e));
  }
  if (!r) return void out.scrollIntoView({ block: "nearest" });
  const url = URL.createObjectURL(new Blob([r.text], { type: "text/plain" }));
  const a = h("a", { href: url, download: r.name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  const list = (title, rows) => (rows.length ? [h("p", {}, title), h("ul", { class: "muted" }, rows.map((x) => h("li", {}, say(x))))] : null);
  add(clear(out),
    h("p", {}, h("b", {}, `${r.name} is saved. `), `${r.takes} ${r.takes === 1 ? "version" : "versions"} and ${r.sounds} ${r.sounds === 1 ? "sound" : "sounds"} over ${fmt.tc(r.length_s)}.`),
    list("Empty in the picture, no version in the cut:", texts(r.gaps)), list("Left out:", texts(r.left_out)));
  out.scrollIntoView({ block: "nearest" });
}

export const filmWords = () => `${act("save_film").words} makes one video of every scene in order, with its versions, its sound and its lines, and with captions if you want them. Render Quick Preview makes a small one to judge the timing by, with pictures where no version is yet. To go on in an editing program, use ${act("save_edit_list").words} under More instead.`;
const texts = (x) => (Array.isArray(x) ? x.map(String) : []);
