// barsheet: the Storyboard step (#/p/<world>/f/<film>/storyboard[/<scene>[/<shot>|/rehearse]]). The scene's rows above choose; the
// page under them is the one thing chosen, a shot or the scene itself: at the left its properties, one form with one Update and
// one Cancel in the bar; at the right what belongs to it (a shot's links, picture and notes; a scene's beats and shots). The
// presses in the bar are the same ones, in the same words, whatever state the thing is in. The film's home shows a shot's form and its bar
// too (formFor, shotProps, shotBar), so what is typed there and not saved stands here as well.

import { LINKS, NOTE_FOR } from "../schema.js";
import { held, hold, letGo } from "../kept.js";
import { act, sign, byAi } from "../icons.js";
import { lookedUp } from "../lookedup.js";
import { api } from "../api.js";
import { h, clear, fmt, button, errorText, attempt, openFile, lightbox, spinner, moreMenu, toast } from "../ui.js";
import { activityItem, undoItem } from "../activity.js";
import { assumedCard } from "../assumed.js";
import { versionMenu } from "../verdicts.js";
import { openSceneAdd, openTextForm, openFlagAdd, openJobAdd, worldMaker } from "../forms.js";
import { reportsBlock } from "../panels.js";
import { reviewItem } from "../runs.js";
import { askDraft, boardPress } from "../routines.js";
import { openClipFilm } from "../clipfilm.js";
import { stepHref } from "../nav.js";
import { continuityBlock } from "../continuity.js";
import { sceneLooks } from "../guises.js";
import { setBar, press, afterSave, note } from "../bar.js";
import { redraw, control, formOf, props, whoKey, plainHead, links, refList, columns, chooseFirst } from "../thing.js";
import { ref, fieldOf } from "../kinds.js";
import { titleOf, inWords, known, numberOf } from "../names.js";
import { addBeat, moveBeat, removeBeat, copyItem, removeItem, spentStays, rehearseRun } from "../things.js";
import { roughStillsPress } from "../roughstills.js";
import { addShot, makePicture, pictureWords, ownPicture, chooseFile, PICTURES } from "../newshot.js";
import { SIZES, LENSES, HEIGHTS, MOVES } from "../words.js";
import { lastFilm, readFilm } from "../filmdata.js";
import { frameOf } from "../sceneview.js";
import { rehearsal } from "../rehearse.js";
import { ai } from "../models.js";

const enc = encodeURIComponent;
const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => String(Number(Number(x).toFixed(2)));
const TEXTS = [["beats", "Beats"], ["plan", "Shot plan"], ["stills", "Stills"], ["previs", "Pre-vis"], ["blockout", "Blockout"]];
const PIC_WORDS = { board: "Its own picture", still: "From the scene's stills", plate: "The place", previs: "From the pre-vis" };

let live = null; // {el, box, project, film, ctx, scenes, model, sig, req, open: Set, pic: Map, reports}

// ----------------------------------------------------------------------------- data
const filmFacts = (L) => arr(L.ctx.data && L.ctx.data.films).find((f) => f.id === L.film) || {};
const sceneNow = (L) => L.scenes.find((s) => s.id === L.ctx.params[0]) || L.scenes[0] || null;
const inTime = (shots) => [...shots].sort((a, b) => ((a.range_s || [1e9])[0] - (b.range_s || [1e9])[0]));
const at = (L, sid, shot) => `${stepHref(L.project, L.film, "storyboard", sid)}${shot ? `/${enc(shot)}` : ""}`;
/** A quick picture for every shot of the film that has none, as a row of More. */
const roughItem = (L) => { const r = roughStillsPress(L.ctx, L.film); return r && [r.label, r.onClick, r.disabled ? r.title : ""]; };
const go = (L, step, item) => stepHref(L.project, L.film, step, item);

/** The scenes of the board as this page and the film's home read them: the shots in their order, no list missing. */
export const scenesOf = (board) => arr(board && board.scenes).map((sc) => ({ ...sc, shots: inTime(arr(sc.shots)), history: arr(sc.history), beats: arr(sc.beats), rungs: sc.rungs || {}, facts: arr(sc.facts) }));

async function refresh(L) {
  const mine = ++L.req;
  const reads = readFilm(L.project, L.ctx.data, { film: L.film });
  const [board, model] = await Promise.all([reads.board, reads.model.catch(() => L.model)]);
  if (live !== L || mine !== L.req) return;
  L.scenes = scenesOf(board);
  L.model = model;
  paint(L, true);
}

const again = (L) => L.ctx.refreshAll().catch((e) => note(errorText(e)));

function paint(L, fresh = false) {
  const sc = sceneNow(L);
  const id = L.ctx.params[1] || null;
  const playing = sc && id === "rehearse";
  if (L.stage && !playing) endRehearsal(L);
  if (playing) return paintRehearsal(L, sc);
  const shot = sc && id ? sc.shots.find((s) => s.id === id) || sc.history.find((s) => s.id === id) : null;
  if (!sc) return paintNone(L);
  if (shot) return paintShot(L, sc, shot);
  if (id && !fresh) return paintWait(L); // a shot added a moment ago: the read that is on its way has it
  return paintScene(L, sc);
}

/** Until the thing at this address is read: never the one before it, whose presses would act on what is no longer open. */
function paintWait(L) {
  L.shown = null;
  redraw(L.box, ["wait", L.ctx.params], () => h("div", { class: "muted st-wait" }, spinner(), " Loading the storyboard..."));
  setBar(null);
}

// ----------------------------------------------------------------------------- the form of the thing that is open
const FORMS = new Map(); // "<world>|<thing>" -> {F, paint}: what is changed and not saved is there again when its thing is opened again

/** The form a thing's properties are saved with. paint: set by the page that shows it, called when it is changed, saved or taken back. */
export function formFor(L, key, said) {
  const id = `${L.project}|${key}`;
  if (!FORMS.has(id)) {
    const x = { F: formOf(L.ctx, { said }), paint: null };
    x.F.onChange(() => x.paint && x.paint());
    FORMS.set(id, x);
  }
  return FORMS.get(id);
}

/** Save it; where a value was refused, that field comes into view. */
async function saveForm(L, F) {
  if (await F.save()) return;
  const said = [...L.box.querySelectorAll(".props-v .hint.red")].find((x) => x.textContent);
  if (said) said.parentElement.scrollIntoView({ block: "center" });
}

/** The two presses a form has, both off while nothing is changed: {all: [update, cancel], sync}. */
function formPresses(L, F, name, { small = false, find = null } = {}) {
  const kind = small ? "small" : "";
  const all = [press({ label: act(name), key: "update", kind, onClick: () => saveForm(L, F) }, !small), press({ label: act("cancel"), key: "cancel", kind, onClick: () => F.cancel() })];
  const sync = () => {
    const busy = F.busy();
    const none = !F.dirty();
    const wait = none || F.ready() ? "" : chooseFirst(F.clashes()); // all that is left to save waits for a choice at its field
    for (const b of new Set([...all, ...(find ? find() : [])])) { // those of a bar that is drawn later too
      const update = b.dataset.key.endsWith(":update");
      b.disabled = busy || none || Boolean(update && wait);
      b.title = busy ? "" : none ? "Nothing is changed" : update ? wait : "";
    }
  };
  return { all, sync };
}

/** The bar of a thing with a form: Update, Cancel, then the presses it always has, then More. L.on(): whether its page is still open. */
function setFormBar(L, x, name, { others, ...spec }) {
  const inBar = () => [...document.getElementById("bar").querySelectorAll("[data-key]")].filter((b) => ["bar:update", "bar:cancel"].includes(b.dataset.key));
  const { all, sync } = formPresses(L, x.F, name, { find: inBar });
  L.shown = x;
  x.paint = () => { if (L.on() && L.shown === x) sync(); };
  setBar({ ...spec, others: [...all, ...others] });
  x.paint();
}

/** The name of a thing as a row of its form: the desk's own name for it stands there, faint, until it has one. */
function nameRow(key, body) {
  const x = known(key) || {};
  return { key: "name", kind: "text", value: x.own ? x.name : "", placeholder: x.name || "Give it a name", body, parse: (v) => { if (v.length > 80) throw new Error("A name has at most 80 characters."); return v; } };
}

// ----------------------------------------------------------------------------- no scene yet
function paintNone(L) {
  const f = filmFacts(L);
  const from = f.has_script ? "script" : null;
  L.ctx.setFocus({ view: "story", label: "the storyboard" });
  redraw(L.box, ["none", from], () => columns(h("div", {}, h("h1", { class: "th-name plain" }, "No scenes yet"),
    h("p", { class: "muted" }, from ? `A scene holds the beats, the shots that show them, and the takes that film them. ${ai()} can cut the script into scenes, or you add one.` : "A scene holds the beats and the shots that show them. Write the script first, add a scene and begin there, or start from a video."))));
  const add = { label: act("add_scene"), onClick: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(at(L, sid))) };
  const video = { label: act("start_from_video"), onClick: () => openClipFilm(L.ctx).catch((e) => toast(errorText(e), "error")) };
  const draft = { label: act("write_ai", `Have ${ai()} Draft the Scenes`), onClick: () => askDraft(L.ctx, "script-to-scenes", L.film) };
  const all = boardPress(L.ctx, `Have ${ai()} write the storyboard`);
  setBar(from || all ? { main: all || draft, others: [add, video], more: all && from ? [[act("write_ai", "Draft Only the Scenes"), draft.onClick]] : [] } : { main: add, others: [video, { label: act("open", "Go to the Script"), href: go(L, "script") }] });
}

// ----------------------------------------------------------------------------- a shot
const isQuick = (shot) => Boolean(shot.pictures && shot.pictures.board && shot.pictures.board.rough); // its own picture is a rough still

/** The pictures of a shot, the one that shows it first, as the server orders them (App.pictures_of): a rough still comes after every other. */
export const filesOf = (shot) => {
  const p = shot.pictures || {};
  const own = [["board", p.board && p.board.file]];
  const rest = [["still", p.still], ["plate", p.plate], ...arr(p.previs).map((f) => ["previs", f])];
  return (isQuick(shot) ? [...rest, ...own] : [...own, ...rest]).filter(([, f]) => f && f.exists);
};

/** Where a shot stands in the newest take of its run that has a file: {file, n, job, at}; null when there is none. */
function filmed(L, sc, shot) {
  const F = lastFilm(L.project, L.film);
  const job = shot.job && arr(F && F.takes && F.takes.jobs).find((j) => j.id === shot.job.id);
  const f = job && frameOf(job, sc.shots, shot);
  return f && { ...f, job: job.id };
}

/** The picture shown for a shot, and under it which one it is: its own, else as it came in the newest version, else what the scene has, else its rough still. */
function pictureOf(L, sc, shot) {
  const files = filesOf(shot);
  const f = filmed(L, sc, shot);
  const own = files.filter(([k]) => k === "board");
  const first = isQuick(shot) ? [] : own;
  const all = [...first, ...(f ? [["filmed", f.file]] : []), ...files.filter((x) => !first.includes(x))];
  if (!all.length) return h("div", { class: "pic-none" }, h("div", {}, "No picture yet"), h("div", { class: "small faint" }, "You can drop one here."));
  const i = Math.max(0, all.findIndex(([k, x]) => `${k} ${x.url}` === L.pic.get(shot.id)));
  const [kind, file] = all[i];
  const looked = all.filter(([k]) => k !== "filmed").map(([, x]) => x);
  const words = (k) => (k === "filmed" ? `As it came in ${inWords(`take:${f.job}/${f.n}`)}` : k === "board" && isQuick(shot) ? "Rough still" : PIC_WORDS[k]);
  return [kind === "filmed" ? h("video", { class: "pic-big", src: `${file.url}#t=${num(f.at)}`, preload: "metadata", muted: true, title: `Open ${inWords(`take:${f.job}/${f.n}`)}`, on: { click: () => L.ctx.navigate(`${go(L, "shoot", f.job)}/${f.n}`) } })
    : file.kind === "video" ? h("video", { class: "pic-big", src: file.url, controls: true, preload: "metadata" })
      : h("img", { class: "pic-big", src: file.url, alt: `The picture of ${titleOf(`shot:${shot.id}`)}`, on: { click: () => (looked.every((x) => x.kind === "image") ? lightbox(looked, looked.indexOf(file)) : openFile(file, L.project, looked)) } }),
  h("div", { class: "row wrap pic-say" }, all.length === 1 ? words(kind) : all.map(([k, x], n) => {
    const b = button(words(k), { small: true, kind: n === i ? "on" : "ghost", title: x.name, onClick: () => { L.pic.set(shot.id, `${k} ${x.url}`); L.box.dataset.sig = ""; paint(L); } });
    b.setAttribute("aria-pressed", String(n === i));
    return b;
  }), kind === "board" ? versionMenu(L.project, { scope: shot.id, kind: "board", what: "its picture" }, shot.pictures.board, () => again(L)) : null),
  own.length ? null : h("p", { class: "pic-say" }, "This shot has no picture of its own.")];
}

/** Takes the shot's own picture off; the file and what Assets holds stay. */
function removePicture(L, sc, shot) {
  const off = !(shot.pictures && shot.pictures.board && shot.pictures.board.file);
  return button(act("remove_picture"), { small: true, disabled: off, title: off ? "This shot has no picture of its own." : "The shot has no picture of its own after it. The file is kept.",
    onClick: () => write(L, { op: "shot.picture.remove", scene: sc.id, id: shot.id }, "Picture removed.") });
}

/** A shot's picture and the presses on it. Nothing a take sends is ever read from here (casting.py, targets.py): a take sends the library's
    pictures that stand in its own list, and only a picture made here is one of the library's. */
function pictureBlock(L, sc, shot, old) {
  return h("section", { class: "st-pic" }, h("h2", {}, "Picture"), pictureOf(L, sc, shot),
    old ? null : [h("p", { class: "pic-say" }, `Optional. A storyboard frame for you: no take sends it by itself. A generated one goes with a take only when you attach it there, under "${fieldOf("job", "refs").label}".`),
      h("div", { class: "row wrap" },
        button(pictureWords(["local", "hand"].includes((worldMaker(L.model) || {}).how)), { small: true, title: "Opens its prompt first. Nothing starts yet.", onClick: () => makePicture(L.ctx, sc, shot) }),
        button(act("attach_picture"), { small: true, title: "A picture file of yours", onClick: () => chooseFile(PICTURES, (f) => ownPicture(L.ctx, shot, f)) }),
        removePicture(L, sc, shot))]);
}

function notesOf(L, shot) {
  const key = `${L.project}\n${shot.id}`;
  const area = h("textarea", { class: "textarea", rows: 2, placeholder: "Write a note", dataset: { key: `note:${shot.id}`, kept: "" }, attrs: { "aria-label": "Write a note" } });
  area.value = held(key) || "";
  const addIt = button(act("note", "Add the Note"), { small: true, onClick: async () => {
    const text = area.value.trim();
    addIt.disabled = true;
    if (await attempt(() => api.note(L.project, { scope: shot.id, text }))) {
      letGo(key);
      area.value = "";
      await again(L);
    }
    sync();
  } });
  const sync = () => { addIt.disabled = false; addIt.hidden = !area.value.trim(); };
  area.addEventListener("input", () => { hold(key, area.value); sync(); });
  sync();
  const list = arr(shot.notes).filter(Boolean).map((n, i) => ({ ...n, i })).sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")) || b.i - a.i);
  return [h("h2", {}, "Notes"), area, h("div", { class: "row st-note-add" }, addIt),
    list.map((n) => h("div", { class: "st-note" }, h("div", {}, n.text || ""), h("div", { class: "small faint" }, [n.for ? NOTE_FOR[n.for] : "", typeof n.t === "number" ? `${num(n.t)} s into it` : "", n.done ? "Done" : "", n.by === "director" ? "You" : n.by || "", n.date ? fmt.datetime(n.date) : ""].filter(Boolean).join(", "))))];
}

const rowOf = (sc, shot) => (key, kind, more = {}) => ({ key, kind, value: shot[key], by: (shot.made || {})[key], body: (v) => ({ op: "shot.set", scene: sc.id, id: shot.id, [key]: v }), ...more });
const number = (what) => (v) => { const n = Number(String(v).replace(/\s*(mm|s)$/i, "").replace(",", ".")); if (!(n > 0)) throw new Error(`${what} is a number above 0.`); return n; };

/** What a shot's playing is made of: its action, its length and the four answers of its acting. The rehearsal shows the same. */
const actingRows = (shot, row) => ({
  action: row("action", "area", { placeholder: "What we see, and how it is played" }),
  length: row("length", "text", { value: shot.range_s ? `${num(shot.range_s[1] - shot.range_s[0])} s` : "", by: (shot.made || {}).range_s, made: "range_s", parse: number("The length"), said: "Saved. The shots after it moved along." }),
  played: [
    row("want", "area", { placeholder: "To be asked to stay" }),
    row("turn", "area", { placeholder: "When the clasp shuts, her smile goes and her eyes drop to it" }),
    row("reaction", "area", { placeholder: "He hears it before he looks: his hands stop" }),
    row("pause", "text", { placeholder: "1.5 s after the clasp shuts" }),
    row("windup", "area", { placeholder: "From 4.8 s the fist goes far back and holds until 5.4 s; then down in one smeared drawing" }),
    row("impact", "area", { placeholder: "At 5.7 s one drawing takes over the picture: black and white rays with a streak of red" }),
    row("details", "area", { placeholder: "He holds the cloth of the robe; his legs are free" }),
  ],
});
const playedHead = (L, sc, shot) => h("div", { class: "row wrap st-played" }, h("h2", {}, "How it is played"), button(act("write_ai", `Have ${ai()} Work It Out`), { small: true, title: `${ai()} fills in what is empty here, from the script and the shots around it. What you wrote stays.`, onClick: () => askActing(L, sc, [shot]) }));

/** The form of a shot. */
export function shotProps(L, sc, shot, F) {
  const item = `shot:${shot.id}`;
  const row = rowOf(sc, shot);
  const places = [["", sc.location ? `As the scene: ${sc.location}` : "None"], ...arr(L.model && L.model.locations).map((x) => [x.name, x.name])];
  const { action, length, played } = actingRows(shot, row);
  const first = [
    nameRow(item, (name) => ({ op: "shot.set", scene: sc.id, id: shot.id, name })),
    action,
    length,
    shot.range_s ? { key: "range_s", node: h("div", { class: "props-say muted" }, `${num(shot.range_s[0])} to ${num(shot.range_s[1])} s`) } : null,
    row("beats", "text", { placeholder: "Like 3, 4", value: arr(shot.beats).join(", ") }),
  ];
  const frame = [
    row("cast", "checks", { options: arr(L.model && L.model.cast).map((c) => c.name), empty: "No characters in this world yet: add one on Assets" }),
    row("location", "select", { options: places }),
    row("props", "checks", { options: arr(L.model && L.model.props).map((p) => p.name), empty: "No props in this world yet: add one on Assets" }),
    row("size", "pick", { options: SIZES }),
    row("lens", "pick", { options: LENSES, show: (v) => `${v} mm`, parse: number("The lens") }),
    row("height", "pick", { options: HEIGHTS }),
    row("move", "pick", { options: MOVES }),
  ];
  const rest = [row("staging", "area"), row("why", "area"), row("intent", "area"), row("cut_out", "area"), row("angle", "text")];
  return [props(L.ctx, item, first, F), whoKey([...first, ...played, ...frame, ...rest].some((r) => r && r.by === "ai")),
    playedHead(L, sc, shot), props(L.ctx, item, played, F),
    h("h2", {}, "In the frame"), props(L.ctx, item, frame, F),
    h("h2", {}, "More about this shot"), props(L.ctx, item, rest, F)];
}

/** Claude works the acting of these shots out, in the chat: what is empty is filled in, the director's own words stay. */
function askActing(L, sc, shots) {
  const [key, one] = shots.length === 1 ? [`shot:${shots[0].id}`, true] : [`scene:${sc.id}`, false];
  L.ctx.discuss(key, titleOf(key), { mode: "do", send: true, text: `Work out how ${one ? "this shot is" : "the shots of this scene are"} played, by the acting guide (performance-direction.md), from the script, the beats, the lines and ${one ? "the shots around it" : "each other"}. For ${one ? "it" : `each of ${shots.map((s) => s.id).join(", ")}`} set with fp shot set: --want, what they are after in this moment; --turn, the instant something changes and what shows it; --reaction, who takes it in and what their face does; --pause, a stillness on purpose with where it falls and its seconds, only where the moment needs one and the shot has the time for it; --windup and --impact, only for a blow or a launch, with their seconds; --details, what must be right in the picture. Each in one or two plain sentences that a camera could see. Leave what I wrote. Where the acting does not fit the shot's seconds, say so and by how much; change no length and no prompt. Start nothing.` });
}

function paintShot(L, sc, shot) {
  const key = `shot:${shot.id}`;
  const old = !sc.shots.includes(shot);
  const takes = arr(shot.job && shot.job.takes);
  const x = old ? null : formFor(L, key, "Shot updated.");
  L.ctx.setFocus({ view: "story", label: `shot ${shot.short} of ${sc.id}`, thread: key });
  redraw(L.box, [shot, old, sc.location, sc.beats, sc.name, arr(L.model && L.model.cast).map((c) => c.name), arr(L.model && L.model.locations).map((c) => c.name), arr(L.model && L.model.props).map((c) => c.name), known(key), arr(shot.beats).map((n) => known(`beat:${sc.id}/${n}`)), shot.job && known(`job:${shot.job.id}`), takes.map((t) => known(`take:${shot.job.id}/${t.n}`)), filmed(L, sc, shot)], () => {
    L.reports = reportsBlock(L.ctx, key);
    const right = h("div", {},
      links([LINKS.shot.beat, [arr(shot.beats).map((n) => ref(`beat:${sc.id}/${n}`, at(L, sc.id))),
        arr(shot.cast).map((n) => ref(`cast:${n}`, go(L, "assets", `cast:${n}`))), shot.place ? ref(`location:${shot.place}`, go(L, "assets", `place:${shot.place}`)) : null, arr(shot.props).map((n) => ref(`prop:${n}`, go(L, "assets", `prop:${n}`)))], "nobody and no beat yet"],
      old ? null : [LINKS.shot.job, [shot.job ? ref(`job:${shot.job.id}`, go(L, "shoot", shot.job.id)) : addTake(L, sc, [shot])]],
      [LINKS.shot.take, refList(takes.map((t) => `take:${shot.job.id}/${t.n}`), (k) => `${go(L, "shoot", shot.job.id)}/${k.split("/").pop()}`)]),
      pictureBlock(L, sc, shot, old), L.reports.el, notesOf(L, shot));
    if (!old) dropsPicture(L, right, shot);
    return columns(h("div", {}, plainHead(old ? titleOf(key) : numberOf(key), key),
      old ? h("p", { class: "muted" }, "An earlier shot: the plan in use does not have it any more.") : shotProps(L, sc, shot, x.F)), right);
  });
  L.reports.reload();
  if (old) return setBar({ state: shotState(sc, shot), main: { label: act("open", "Back to the Scene"), href: at(L, sc.id) }, what: titleOf(key), more: [activityItem(L.ctx, key, titleOf(key))] });
  return shotBar(L, sc, shot, x);
}

const shotState = (sc, shot) => [sc.name || sc.id, shot.range_s ? `, ${num(shot.range_s[0])} to ${num(shot.range_s[1])} s` : ""];

/** The bar of a shot, on its page and on the film's home. stays: that home, which stays open after a shot was added, copied or deleted:
    {open(id): shows the one that was added, more: its own rows}. */
export function shotBar(L, sc, shot, x, stays = null) {
  const key = `shot:${shot.id}`;
  const row = sc.shots.filter((s) => s.range_s);
  const i = row.indexOf(shot);
  const has = filesOf(shot).some(([k]) => k === "board");
  const step = (way) => () => write(L, { op: "shot.set", scene: sc.id, id: shot.id, step: way }, `Moved ${way}.`);
  return setFormBar(L, x, "update_shot", {
    state: shotState(sc, shot), what: titleOf(key),
    others: [{ label: act("add_shot"), title: "Adds a shot after this one", onClick: () => addShot(L.ctx, sc, { after: shot.id }, null, stays && stays.open) },
      { label: act("delete_shot"), onClick: removeItem(L.ctx, "shot", key, { op: "shot.remove", scene: sc.id, id: shot.id }, stays ? null : at(L, sc.id))[1] }],
    ask: () => L.ctx.askAi(key, titleOf(key), { fields: x.F.fields(), title: "this shot" }),
    more: [
      ...(stays ? stays.more : []),
      i > 0 ? [act("move_earlier"), step("earlier")] : null,
      i >= 0 && i < row.length - 1 ? [act("move_later"), step("later")] : null,
      [byAi(act("check", "Check What It Needs"), { reads: true }), () => L.ctx.discuss(key, titleOf(key), { mode: "review", send: true, text: `List what shot ${shot.short} of ${sc.id} still needs before its take: facts only.` })],
      roughItem(L),
      has ? reviewItem(L.ctx, key, `the picture of ${titleOf(key)}`) : null,
      undoItem(L.ctx, key, titleOf(key)),
      activityItem(L.ctx, key, titleOf(key)),
      copyItem(L.ctx, { op: "shot.copy", scene: sc.id, id: shot.id }, stays ? null : (id) => at(L, sc.id, id))],
  });
}

/** Where no take films a shot yet: the press that adds one, with these shots in it. Nothing starts. */
export const addTake = (L, sc, shots) => button(act("add_take"), { small: true, onClick: () => openJobAdd(L.ctx, sc.id, (jid) => L.ctx.navigate(go(L, "shoot", jid)), shots.map((s) => s.id)) });

async function write(L, body, said) {
  const res = await attempt(() => api.set(L.project, body));
  if (!res) return false;
  afterSave(L.ctx, res, said);
  await again(L);
  return true;
}

function dropsPicture(L, el, shot) {
  const files = (e) => [...((e.dataTransfer && e.dataTransfer.types) || [])].includes("Files");
  el.addEventListener("dragover", (e) => { if (files(e)) { e.preventDefault(); el.classList.add("st-over"); } });
  el.addEventListener("dragleave", (e) => { if (!el.contains(e.relatedTarget)) el.classList.remove("st-over"); });
  el.addEventListener("drop", (e) => {
    el.classList.remove("st-over");
    if (!files(e)) return;
    e.preventDefault();
    if (e.dataTransfer.files[0]) ownPicture(L.ctx, shot, e.dataTransfer.files[0]);
  });
}

// ----------------------------------------------------------------------------- the scene rehearsed
function paintRehearsal(L, sc) {
  L.ctx.setFocus({ view: "story", label: `the rehearsal of ${sc.id}`, thread: `scene:${sc.id}` });
  if (!L.stage) {
    const holds = (id) => L.scenes.find((x) => x.shots.some((s) => s.id === id));
    const stage = rehearsal({
      ctx: () => L.ctx, film: L.film,
      facts: (id) => [(holds(id) || { shots: [] }).shots.find((s) => s.id === id), known(`shot:${id}`)],
      panel: ({ id }) => {
        const scene = holds(id);
        if (!scene) return null;
        const shot = scene.shots.find((s) => s.id === id);
        const item = `shot:${id}`;
        const { action, length, played } = actingRows(shot, rowOf(scene, shot));
        return [h("h2", {}, h("a", { href: at(L, scene.id, id) }, titleOf(item))), props(L.ctx, item, [action, length]), playedHead(L, scene, shot), props(L.ctx, item, played)];
      },
      bar: () => {
        const scene = sceneNow(L);
        return { main: { label: act("open", "Next: Shoot"), href: go(L, "shoot", `scene:${scene.id}`) }, more: [...paidRuns(L, scene).map((j) => [byAi(act("rehearse", `Rehearse ${numberOf(`job:${j.id}`)} in H3`)), () => rehearseRun(L.ctx, { ...j, scene: scene.id })]), actingItem(L, scene)] };
      },
    });
    L.stage = stage;
    L.box.hidden = true;
    L.el.appendChild(L.stage.el);
  }
  return L.stage.update(sc.id);
}

function endRehearsal(L) {
  L.stage.stop();
  L.stage.el.remove();
  L.stage = null;
  L.box.hidden = false;
}

/** The scene's takes that cost money: each can be seen first in H3, on this PC. */
const paidRuns = (L, sc) => arr((arr(L.ctx.data && L.ctx.data.scenes).find((s) => s.id === sc.id) || {}).jobs).filter((j) => j.on_ladder && !["h3", "own"].includes(j.target) && arr(j.shots).length);

const actingItem = (L, sc) => (sc.shots.length ? [act("write_ai", `Have ${ai()} Work Out the Acting`), () => askActing(L, sc, sc.shots)] : null);

// ----------------------------------------------------------------------------- the scene itself
const addedIn = (L, sc) => ({ scope: sc.id, kind: "beats", v: sc.rungs.beats.v, seen: sc.rungs.beats.seen, items: arr(sc.assumed), marked: sc.beats.filter((b) => b.added).length, what: "the beats", onDone: () => again(L) });

// What is typed in a beat is kept by its number, and a number passes to another beat when one is removed, moved or put in before it.
const BEATS = new Map(); // "<world>|<scene>" -> the words of its beats as they were last shown
const beatForm = (L, sc, n) => formFor(L, `beat:${sc.id}/${n}`, "Beat updated.").F;
const beatWords = (L, sc, n) => `${L.project}|scene:${sc.id}|beat${n}`; // as control() keeps them

/** What is typed and not saved goes to where its beat stands now: the one that says what it was typed over. A beat changed in place keeps it,
    and says so at the field; that of a beat that is gone is let go. -> {number before: number now} of those that went elsewhere. */
function followBeats(L, sc) {
  const id = `${L.project}|${sc.id}`;
  const was = BEATS.get(id);
  const now = sc.beats.map((b) => String(b.text || ""));
  const nums = sc.beats.map((b) => b.n);
  BEATS.set(id, new Map(sc.beats.map((b, i) => [b.n, now[i]])));
  const went = {};
  const found = [];
  const taken = new Set();
  for (const n of new Set([...(was ? was.keys() : []), ...nums])) {
    const kept = held(beatWords(L, sc, n));
    const x = beatForm(L, sc, n).drafts.get(beatWords(L, sc, n)) || (kept && { value: kept.text, over: kept.over });
    if (!x) continue;
    const over = typeof x.over === "string" ? x.over : was && was.get(n);
    const same = (i) => now[i] === over && !taken.has(nums[i]);
    const at = nums.indexOf(n);
    const to = at >= 0 && same(at) ? n : nums.filter((_, i) => same(i)).sort((a, b) => Math.abs(a - n) - Math.abs(b - n))[0]
      ?? (at >= 0 && (!was || was.size === now.length) ? n : null);
    if (to !== null) taken.add(to);
    if (to !== n) found.push([n, to, x]);
  }
  for (const [n] of found) { beatForm(L, sc, n).drafts.delete(beatWords(L, sc, n)); letGo(beatWords(L, sc, n)); }
  for (const [n, to, x] of found) {
    if (to === null) { toast(`What you had typed in beat ${n} and not saved is let go: that beat is gone.`); continue; }
    went[n] = to;
    beatForm(L, sc, to).drafts.set(beatWords(L, sc, to), x);
    hold(beatWords(L, sc, to), { text: x.value.trim(), over: x.over });
  }
  return went;
}

function beatRow(L, sc, b, made) {
  const v = sc.rungs.beats;
  const shots = h("div", { class: "row wrap st-by" }, made.length ? made.map((s) => ref(`shot:${s.id}`, at(L, sc.id, s.id))) : [h("span", { class: "faint" }, "No shot shows it yet"), button(act("add_shot"), { small: true, onClick: () => addShot(L.ctx, sc, {}, b.n) })]);
  const mark = b.added ? h("div", { class: "asm-mark" }, "AI added this.") : null;
  if (!v) return h("tr", {}, h("td", { class: "st-n" }, `${b.n}.`), h("td", {}, b.text || "", mark, shots));
  const x = formFor(L, `beat:${sc.id}/${b.n}`, "Beat updated.");
  const words = control(L.ctx, { key: `beat${b.n}`, item: `scene:${sc.id}`, label: `Beat ${b.n}`, kind: "area", value: b.text || "", form: x.F,
    body: (text) => ({ op: "beat.set", scope: sc.id, kind: "beats", v: v.v, base: v.seen, n: b.n, text }) });
  const { all, sync } = formPresses(L, x.F, "update_beat", { small: true });
  for (const [i, el] of all.entries()) el.dataset.key = `beat:${b.n}:${i ? "cancel" : "update"}`;
  x.paint = sync;
  return h("tr", {}, h("td", { class: "st-n" }, `${b.n}.`), h("td", {}, words, mark, shots, h("div", { class: "row wrap st-acts" }, all,
    button(act("delete_beat"), { small: true, onClick: () => removeBeat(L.ctx, sc, b.n) }),
    moreMenu(`beat ${b.n}`, [b.n > sc.beats[0].n ? [act("move_earlier"), () => moveBeat(L.ctx, sc, b.n, "earlier")] : null,
      b.n < sc.beats[sc.beats.length - 1].n ? [act("move_later"), () => moveBeat(L.ctx, sc, b.n, "later")] : null,
      made.length ? [act("add_shot"), () => addShot(L.ctx, sc, { after: made[made.length - 1].id }, b.n)] : null]))));
}

function beatsAndShots(L, sc) {
  const shows = (s, n) => arr(s.beats).includes(n);
  const secs = (s) => (s.range_s ? `${num(s.range_s[1] - s.range_s[0])} s` : "");
  return [h("h2", {}, "Beats"),
    sc.beats.length ? h("table", { class: "rows st-beats" }, h("tbody", {}, sc.beats.map((b) => beatRow(L, sc, b, sc.shots.filter((s) => shows(s, b.n))))))
      : h("p", { class: "muted" }, "No beats yet. A beat is one thing the audience learns; each shot shows one or more of them."),
    h("div", { class: "row wrap st-acts" }, button(act("add_beat"), { small: true, onClick: () => addBeat(L.ctx, sc) })),
    sc.beats_problem ? h("p", { class: "small muted" }, `The beats could not be read: ${sc.beats_problem}`) : null,
    sc.rungs.beats ? assumedCard(L.ctx, addedIn(L, sc)) : null,
    h("h2", {}, "Shots"),
    sc.shots.length ? h("table", { class: "rows" }, h("tbody", {}, sc.shots.map((s) => h("tr", {}, h("td", {}, ref(`shot:${s.id}`, at(L, sc.id, s.id))), h("td", { class: "muted st-len" }, secs(s)),
      h("td", { class: "faint" }, sc.beats.length && !sc.beats.some((b) => shows(s, b.n)) ? "shows no beat" : "")))))
      : h("p", { class: "muted" }, "No shots yet."),
    h("div", { class: "row wrap st-acts" }, button(act("add_shot"), { small: true, onClick: () => addShot(L.ctx, sc) })),
    sc.plan_problem ? h("p", { class: "small muted" }, `The plan could not be read: ${sc.plan_problem}`) : null];
}

function fold(L, key, words, inside) {
  return h("details", { class: "fold-p", open: L.open.has(key), on: { toggle: (e) => { if (e.target === e.currentTarget) L.open[e.currentTarget.open ? "add" : "delete"](key); } } }, h("summary", { dataset: { key: `fold:${key}` } }, words), inside);
}

/** The scene's texts and guides: each one's version, and the press that opens or writes it. */
function textsOf(L, sc) {
  return h("table", { class: "rows" }, h("tbody", {}, TEXTS.map(([kind, label]) => {
    const v = sc.rungs[kind];
    const what = `the ${label.toLowerCase()} of ${inWords(`scene:${sc.id}`)}`;
    const thread = `rung:${sc.id}/${kind}`;
    const words = kind === "beats" || kind === "plan";
    const file = v && v.file;
    const write = words ? button(act("write", v ? "Edit" : "Write It"), { small: true, onClick: () => openTextForm(L.ctx, sc.id, kind, { start: (sc.starts || {})[kind], textUrl: file ? file.text_url : null, version: v ? `${label.toLowerCase()} ${v.v}` : null }) }) : null;
    if (!v && !words) return null;
    return h("tr", {}, h("td", {}, h("div", {}, label), h("div", { class: "small muted" }, v ? [v.date ? fmt.date(v.date) : "", file && !file.exists ? "its file is gone" : ""].filter(Boolean).join(", ") : "not written yet"), v ? lookedUp(v.looked_up) : null),
      h("td", {}, h("div", { class: "row wrap" },
        file && file.exists ? button(act("open", words ? "Read" : "Open"), { small: true, onClick: () => openFile(file, L.project) }) : null, write,
        v ? versionMenu(L.project, { scope: sc.id, kind, text: words, what }, v, () => again(L)) : null,
        v ? moreMenu(what, [words ? null : reviewItem(L.ctx, thread, what), words ? undoItem(L.ctx, thread, what) : null, activityItem(L.ctx, thread, what)]) : null)));
  })));
}

function paintScene(L, sc) {
  const key = `scene:${sc.id}`;
  const f = filmFacts(L);
  const stands = arr(L.ctx.data && L.ctx.data.scenes).find((s) => s.id === sc.id) || {};
  const jobs = arr(stands.jobs).filter((j) => j.on_ladder !== false);
  const bare = sc.shots.filter((s) => !s.job);
  const x = formFor(L, key, "Scene updated.");
  L.ctx.setFocus({ view: "story", label: `the scene ${sc.id}`, thread: key });
  const places = arr(L.model && L.model.locations).map((p) => p.name);
  const fact = (p) => ({ key: p.key, label: p.label, ...(p.key === "location" ? { kind: "select", options: [["", "None"], ...places.map((n) => [n, n])] } : { kind: "area" }), value: p.value, by: p.by, body: (v) => ({ op: "scene.set", sid: sc.id, [p.key]: v }) });
  const went = followBeats(L, sc);
  const field = (n) => `f:scene:${sc.id}:beat${n}`; // as control() names it
  redraw(L.box, [sc, places, f.has_script, f.has_story, known(key), jobs.map((j) => known(`job:${j.id}`)), sc.shots.map((s) => known(`shot:${s.id}`)), sc.beats.map((b) => known(`beat:${sc.id}/${b.n}`))], () => columns(
    h("div", {}, plainHead(numberOf(key), key),
      props(L.ctx, key, [nameRow(key, (name) => ({ op: "scene.set", sid: sc.id, name })),
        ...[...sc.facts].sort((a, b) => (b.key === "location") - (a.key === "location")).flatMap((p) => [fact(p), ...(p.key === "location" ? sceneLooks(sc) : [])])], x.F),
      whoKey(sc.facts.some((p) => p.value && p.by === "ai")),
      continuityBlock(L.ctx, sc, { open: L.open, film: L.film, hasText: !!f.has_script })),
    h("div", {}, beatsAndShots(L, sc),
      sc.history.length ? fold(L, `old:${sc.id}`, `${sc.history.length} earlier ${sc.history.length === 1 ? "shot" : "shots"}`, h("div", { class: "row wrap" }, sc.history.map((s) => h("a", { class: "chip", href: at(L, sc.id, s.id) }, s.name || numberOf(`shot:${s.id}`) || "A shot", s.action ? `: ${s.action.slice(0, 50)}` : "")))) : null,
      links([LINKS.scene.script, [f.has_script ? [sign("script", "The script"), go(L, "script")] : f.has_story ? [sign("idea", "The idea"), go(L, "idea")] : null]],
        [LINKS.scene.job, [...refList(jobs.map((j) => `job:${j.id}`), (k) => go(L, "shoot", k.slice(4))), bare.length ? addTake(L, sc, bare) : null]],
        [LINKS.scene.cut, [sc.shots.length ? [sign("cut", "The cut"), go(L, "cut", sc.id)] : null]]),
      fold(L, "texts", "Its texts and guides", textsOf(L, sc)))), (key) => { const n = Object.keys(went).find((x) => field(x) === key); return n ? field(went[n]) : key; });
  const span = sc.shots.reduce((m, s) => Math.max(m, s.range_s ? s.range_s[1] : 0), 0);
  const all = sc.shots.length ? null : boardPress(L.ctx, `Have ${ai()} finish the storyboard`);
  const draft = !sc.beats.length && !sc.shots.length ? [act("write_ai", `Have ${ai()} Write Its Beats`), () => (f.has_script || f.has_story ? askDraft(L.ctx, "beats-from-script", sc.id)
    : L.ctx.discuss(`rung:${sc.id}/beats`, "the beats", { mode: "revise", send: true, text: `Write the purpose card and the beats list for ${sc.id}.` }))]
    : !sc.shots.length ? [act("write_ai", `Have ${ai()} Write Its Shots`), () => askDraft(L.ctx, "plan-from-beats", sc.id)]
      : arr(stands.needs).some((n) => n.rung === "beats") ? [byAi(act("beats_from_shots")), () => askDraft(L.ctx, "beats-from-shots", sc.id)] : null;
  const place = L.scenes.indexOf(sc);
  const order = (to) => () => write(L, { op: "scene.set", sid: sc.id, order: to.order }, "Moved."); // the tool puts the others behind it
  setFormBar(L, x, "update_scene", {
    state: sc.parked ? "Parked, not in the film" : sc.shots.length ? `${sc.shots.length} ${sc.shots.length === 1 ? "shot" : "shots"}, ${num(span)} s` : "", what: titleOf(key),
    others: [{ label: act("add_shot"), onClick: () => addShot(L.ctx, sc) }, { label: act("add_beat"), onClick: () => addBeat(L.ctx, sc) },
      { label: act(sc.parked ? "unpark_scene" : "park_scene"), title: sc.parked ? "It takes its place in the film again, with its cut as it was." : "Out of the film, its cut and its numbers. It is kept with its shots and takes, at the end of the list of scenes.",
        onClick: () => write(L, { op: "scene.park", sid: sc.id, on: !sc.parked }, sc.parked ? "It is back in the film." : "Parked. It is kept, and not in the film.") }],
    ask: () => L.ctx.askAi(key, titleOf(key), { title: "this scene", fields: [...x.F.fields(), ...sc.beats.flatMap((b) => formFor(L, `beat:${sc.id}/${b.n}`, "Beat updated.").F.fields())] }),
    more: [span > 0 ? [act("rehearse"), () => L.ctx.navigate(at(L, sc.id, "rehearse"))] : null, roughItem(L), draft,
      all && !all.disabled ? [all.label, () => all.onClick()] : null, actingItem(L, sc),
      sc.contact && sc.contact.exists ? [act("open", "Open the Contact Sheet"), () => openFile(sc.contact, L.project)] : null,
      [act("remind"), () => openFlagAdd(L.ctx, key)],
      !sc.parked && place > 0 && L.scenes[place - 1].order !== undefined ? [act("move_earlier"), order(L.scenes[place - 1])] : null,
      undoItem(L.ctx, key, titleOf(key)), activityItem(L.ctx, key, titleOf(key)),
      copyItem(L.ctx, { op: "scene.copy", sid: sc.id }, (sid) => at(L, sid)),
      [act("delete_scene"), removeItem(L.ctx, "scene", key, { op: "scene.remove", sid: sc.id }, go(L, "storyboard"), spentStays(jobs.flatMap((j) => arr(j.takes))))[1]]],
  });
}

// ----------------------------------------------------------------------------- the view
export default {
  async mount(el, ctx) {
    el.classList.add("framed");
    const box = h("div", { class: "stage" }, h("div", { class: "muted st-wait" }, spinner(), " Loading the storyboard..."));
    el.appendChild(box);
    const L = { el, box, project: ctx.project, film: ctx.film, ctx, scenes: null, model: null, req: 0, open: new Set(), pic: new Map(), reports: null, on: () => live === L };
    live = L;
    try {
      await refresh(L);
    } catch (e) {
      if (live === L) clear(box).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },

  async update(ctx) {
    const L = live;
    if (!L) return;
    L.ctx = ctx;
    if (L.scenes && !(L.stage && L.ctx.params[1] === "rehearse")) paint(L); // the thing that was chosen shows at once; what it holds is read again after
    await refresh(L);
  },

  unmount() {
    if (live && live.stage) endRehearsal(live);
    live = null;
  },
};
