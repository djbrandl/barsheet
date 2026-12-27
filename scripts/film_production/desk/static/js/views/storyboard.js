// barsheet: the Storyboard step (#/p/<world>/f/<film>/storyboard[/<scene>[/<shot>|/rehearse]|/reel]). The scene's rows above choose; the
// page under them is the one thing chosen: a shot (its picture, what it is made from and used in, its properties), or the
// scene itself (its beats and which shot shows each, its properties, its texts). Nothing is read in one place and
// changed in another.

import { LINKS } from "../schema.js";
import { held, hold, letGo } from "../kept.js";
import { act, sign, wordsOf, byAi } from "../icons.js";
import { lookedUp } from "../lookedup.js";
import { api } from "../api.js";
import { h, clear, fmt, button, errorText, attempt, openFile, lightbox, spinner, moreMenu } from "../ui.js";
import { activityItem, undoItem } from "../activity.js";
import { assumedCard } from "../assumed.js";
import { versionMenu } from "../verdicts.js";
import { openSceneAdd, openTextForm, openFlagAdd, openJobAdd } from "../forms.js";
import { reportsBlock } from "../panels.js";
import { reviewItem } from "../runs.js";
import { askDraft, boardPress } from "../routines.js";
import { stepHref } from "../nav.js";
import { continuityBlock } from "../continuity.js";
import { sceneLooks } from "../guises.js";
import { setBar, afterSave, note } from "../bar.js";
import { redraw, control, props, whoKey, nameHead, links, refList, columns } from "../thing.js";
import { ref } from "../kinds.js";
import { titleOf, inWords, known, numberOf } from "../names.js";
import { addBeat, moveBeat, removeBeat, copyItem, removeItem, spentStays, rehearseRun } from "../things.js";
import { addShot, makePicture, ownPicture, chooseFile, PICTURES } from "../newshot.js";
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
const isReel = (params) => params[0] === "reel"; // the whole film played, its scenes one after the other
const reelItem = (L) => (L.scenes.length > 1 ? [act("rehearse", "Rehearse the whole film"), () => L.ctx.navigate(at(L, "reel"))] : null);
const go = (L, step, item) => stepHref(L.project, L.film, step, item);

async function refresh(L) {
  const mine = ++L.req;
  const reads = readFilm(L.project, L.ctx.data, { film: L.film });
  const [board, model] = await Promise.all([reads.board, reads.model.catch(() => L.model)]);
  if (live !== L || mine !== L.req) return;
  L.scenes = arr(board.scenes).map((sc) => ({ ...sc, shots: inTime(arr(sc.shots)), history: arr(sc.history), beats: arr(sc.beats), rungs: sc.rungs || {}, facts: arr(sc.facts) }));
  L.model = model;
  paint(L, true);
}

const again = (L) => L.ctx.refreshAll().catch((e) => note(errorText(e)));

function paint(L, fresh = false) {
  const sc = sceneNow(L);
  const id = L.ctx.params[1] || null;
  const playing = sc && (isReel(L.ctx.params) ? "film" : id === "rehearse" && "scene");
  if (L.stage && L.stage.of !== playing) endRehearsal(L);
  if (playing) return paintRehearsal(L, sc, playing);
  const shot = sc && id ? sc.shots.find((s) => s.id === id) || sc.history.find((s) => s.id === id) : null;
  if (!sc) return paintNone(L);
  if (shot) return paintShot(L, sc, shot);
  if (id && !fresh) return undefined; // a shot added a moment ago: the read that is on its way has it
  return paintScene(L, sc);
}

// ----------------------------------------------------------------------------- no scene yet
function paintNone(L) {
  const f = filmFacts(L);
  const from = f.has_script ? "script" : null;
  L.ctx.setFocus({ view: "story", label: "the storyboard" });
  redraw(L.box, ["none", from], () => columns(h("div", {}, h("h1", { class: "th-name plain" }, "No scenes yet"),
    h("p", { class: "muted" }, from ? `A scene holds the beats, the shots that show them, and the runs that make them. ${ai()} can cut the script into scenes, or you add one.` : "A scene holds the beats and the shots that show them. Write the script first, or add a scene and begin there."))));
  const add = { label: act("new", "New scene"), onClick: () => openSceneAdd(L.ctx, (sid) => L.ctx.navigate(at(L, sid))) };
  const draft = { label: act("write_ai", `Have ${ai()} draft the scenes`), onClick: () => askDraft(L.ctx, "script-to-scenes", L.film) };
  const all = boardPress(L.ctx, `Have ${ai()} write the storyboard`);
  setBar(from || all ? { main: all || draft, others: [add], more: all && from ? [[act("write_ai", "Draft only the scenes"), draft.onClick]] : [] } : { main: add, others: [{ label: act("open", "Go to the script"), href: go(L, "script") }] });
}

// ----------------------------------------------------------------------------- a shot
const filesOf = (shot) => {
  const p = shot.pictures || {};
  return [["board", p.board && p.board.file], ["still", p.still], ["plate", p.plate], ...arr(p.previs).map((f) => ["previs", f])].filter(([, f]) => f && f.exists);
};

/** Where a shot stands in the newest take of its run that has a file: {file, n, job, at}; null when there is none. */
function filmed(L, sc, shot) {
  const F = lastFilm(L.project, L.film);
  const job = shot.job && arr(F && F.takes && F.takes.jobs).find((j) => j.id === shot.job.id);
  const f = job && frameOf(job, sc.shots, shot);
  return f && { ...f, job: job.id };
}

function pictureOf(L, sc, shot) {
  const all = filesOf(shot);
  const files = all.map(([, f]) => f);
  if (!all.length) {
    const f = filmed(L, sc, shot);
    if (f) return [h("video", { class: "pic-big", src: `${f.file.url}#t=${num(f.at)}`, preload: "metadata", muted: true, title: "Watch this take", on: { click: () => L.ctx.navigate(`${go(L, "shoot", f.job)}/${f.n}`) } }),
      h("p", { class: "pic-say" }, `As it came in ${inWords(`take:${f.job}/${f.n}`)}. This shot has no picture of its own.`)];
    return h("div", { class: "pic-none" }, h("div", {}, "No picture yet"), h("div", { class: "small faint" }, "Drop one here, or make it with the buttons below."));
  }
  const i = Math.min(L.pic.get(shot.id) || 0, all.length - 1);
  const [kind, file] = all[i];
  return [file.kind === "video" ? h("video", { class: "pic-big", src: file.url, controls: true, preload: "metadata" })
    : h("img", { class: "pic-big", src: file.url, alt: `The picture of ${titleOf(`shot:${shot.id}`)}`, on: { click: () => (files.every((f) => f.kind === "image") ? lightbox(files, i) : openFile(file, L.project, files)) } }),
  h("div", { class: "row wrap pic-say" }, all.length === 1 ? PIC_WORDS[kind] : all.map(([k, f], n) => {
    const b = button(PIC_WORDS[k], { small: true, kind: n === i ? "on" : "ghost", title: f.name, onClick: () => { L.pic.set(shot.id, n); L.box.dataset.sig = ""; paint(L); } });
    b.setAttribute("aria-pressed", String(n === i));
    return b;
  }), kind === "board" && shot.pictures.board ? versionMenu(L.project, { scope: shot.id, kind: "board", what: "its picture" }, shot.pictures.board, () => again(L)) : null)];
}

function notesOf(L, shot) {
  const key = `${L.project}\n${shot.id}`;
  const area = h("textarea", { class: "textarea", rows: 2, placeholder: "Write a note", dataset: { key: `note:${shot.id}`, kept: "" }, attrs: { "aria-label": "Write a note" } });
  area.value = held(key) || "";
  const addIt = button(act("note", "Add the note"), { small: true, onClick: async () => {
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
    list.map((n) => h("div", { class: "st-note" }, h("div", {}, n.text || ""), h("div", { class: "small faint" }, [n.by === "director" ? "You" : n.by || "", n.date ? fmt.datetime(n.date) : ""].filter(Boolean).join(", "))))];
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
  ],
});
const playedHead = (L, sc, shot) => h("div", { class: "row wrap st-played" }, h("h2", {}, "How it is played"), button(act("write_ai", `Have ${ai()} work it out`), { small: true, title: `${ai()} fills in what is empty here, from the script and the shots around it. What you wrote stays.`, onClick: () => askActing(L, sc, [shot]) }));

function shotProps(L, sc, shot) {
  const item = `shot:${shot.id}`;
  const row = rowOf(sc, shot);
  const places = [["", sc.location ? `As the scene: ${sc.location}` : "None"], ...arr(L.model && L.model.locations).map((x) => [x.name, x.name])];
  const { action, length, played } = actingRows(shot, row);
  const first = [
    row("cast", "checks", { options: arr(L.model && L.model.cast).map((c) => c.name), empty: "No characters in this world yet: add one on Assets" }),
    row("location", "select", { options: places }),
    row("props", "checks", { options: arr(L.model && L.model.props).map((p) => p.name), empty: "No props in this world yet: add one on Assets" }),
    row("size", "pick", { options: SIZES }),
    row("lens", "pick", { options: LENSES, show: (v) => `${v} mm`, parse: number("The lens") }),
    row("height", "pick", { options: HEIGHTS }),
    row("move", "pick", { options: MOVES }),
    length,
  ];
  const rest = [
    row("staging", "area"),
    row("why", "area"),
    row("intent", "area"),
    row("cut_out", "area"),
    row("beats", "text", { placeholder: "Like 3, 4", value: arr(shot.beats).join(", ") }),
    row("angle", "text"),
  ];
  const key = `more:${shot.id}`;
  return [props(L.ctx, item, [action]), whoKey([action, ...first, ...played, ...rest].some((r) => r.by === "ai")),
    playedHead(L, sc, shot),
    props(L.ctx, item, played),
    h("h2", {}, "In the frame"), props(L.ctx, item, first),
    h("details", { class: "fold-p", open: L.open.has("more"), dataset: { key }, on: { toggle: (e) => L.open[e.currentTarget.open ? "add" : "delete"]("more") } }, h("summary", {}, "More about this shot"), props(L.ctx, item, rest))];
}

/** Claude works the acting of these shots out, in the chat: what is empty is filled in, the director's own words stay. */
function askActing(L, sc, shots) {
  const [key, one] = shots.length === 1 ? [`shot:${shots[0].id}`, true] : [`scene:${sc.id}`, false];
  L.ctx.discuss(key, titleOf(key), { mode: "do", send: true, text: `Work out how ${one ? "this shot is" : "the shots of this scene are"} played, by the acting guide (performance-direction.md), from the script, the beats, the lines and ${one ? "the shots around it" : "each other"}. For ${one ? "it" : `each of ${shots.map((s) => s.id).join(", ")}`} set with fp shot set: --want, what they are after in this moment; --turn, the instant something changes and what shows it; --reaction, who takes it in and what their face does; --pause, a stillness on purpose with where it falls and its seconds, only where the moment needs one and the shot has the time for it. Each in one or two plain sentences that a camera could see. Leave what I wrote. Where the acting does not fit the shot's seconds, say so and by how much; change no length and no prompt. Start nothing.` });
}

function paintShot(L, sc, shot) {
  const key = `shot:${shot.id}`;
  const old = !sc.shots.includes(shot);
  const row = sc.shots.filter((s) => s.range_s);
  const i = row.indexOf(shot);
  const takes = arr(shot.job && shot.job.takes);
  L.ctx.setFocus({ view: "story", label: `shot ${shot.short} of ${sc.id}`, thread: key });
  redraw(L.box, [shot, sc.location, sc.beats, sc.name, arr(L.model && L.model.cast).map((c) => c.name), arr(L.model && L.model.locations).map((c) => c.name), arr(L.model && L.model.props).map((c) => c.name), known(key), arr(shot.beats).map((n) => known(`beat:${sc.id}/${n}`)), shot.job && known(`job:${shot.job.id}`), takes.map((t) => known(`take:${shot.job.id}/${t.n}`)), !!filmed(L, sc, shot)], () => {
    L.reports = reportsBlock(L.ctx, key);
    const left = h("div", {}, pictureOf(L, sc, shot), L.reports.el, notesOf(L, shot));
    dropsPicture(L, left, shot);
    return columns(left, h("div", {},
      nameHead(L.ctx, key, (name) => ({ op: "shot.set", scene: sc.id, id: shot.id, name })),
      links([LINKS.shot.beat, [arr(shot.beats).map((n) => ref(`beat:${sc.id}/${n}`, at(L, sc.id))),
        arr(shot.cast).map((n) => ref(`cast:${n}`, go(L, "assets", `cast:${n}`))), shot.place ? ref(`location:${shot.place}`, go(L, "assets", `place:${shot.place}`)) : null, arr(shot.props).map((n) => ref(`prop:${n}`, go(L, "assets", `prop:${n}`)))], "nobody and no beat yet"],
      old ? null : [LINKS.shot.job, shot.job ? [ref(`job:${shot.job.id}`, go(L, "shoot", shot.job.id))] : [], "no run yet"],
      [LINKS.shot.take, refList(takes.map((t) => `take:${shot.job.id}/${t.n}`), (k) => `${go(L, "shoot", shot.job.id)}/${k.split("/").pop()}`)]),
      old ? h("p", { class: "muted" }, "An earlier shot: the plan in use does not have it any more.") : shotProps(L, sc, shot)));
  });
  L.reports.reload();
  const has = filesOf(shot).some(([k]) => k === "board");
  const own = { label: act("upload", "Use my own picture"), onClick: () => chooseFile(PICTURES, (f) => ownPicture(L.ctx, shot, f)) };
  const make = { label: act("start", has ? "Make another picture" : "Make its picture"), title: "On this PC, from what this shot says. You can stop it while it runs.", onClick: () => makePicture(L.ctx, sc, shot) };
  const run = shot.job ? { label: act("open", "Open its run"), href: go(L, "shoot", shot.job.id) } : { label: act("new", "New run for it"), onClick: () => openJobAdd(L.ctx, sc.id, (jid) => L.ctx.navigate(go(L, "shoot", jid)), [shot.id]) };
  const step = (way) => () => write(L, { op: "shot.set", scene: sc.id, id: shot.id, step: way }, `Moved ${way}.`);
  setBar({
    state: [sc.name || sc.id, shot.range_s ? `, ${num(shot.range_s[0])} to ${num(shot.range_s[1])} s` : ""],
    others: old ? [] : [{ label: act("new", "New shot after it"), onClick: () => addShot(L.ctx, sc, { after: shot.id }) }, has ? make : own],
    main: old ? { label: act("open", "Back to the scene"), href: at(L, sc.id) } : has ? run : make,
    what: titleOf(key),
    more: old ? [activityItem(L.ctx, key, titleOf(key))] : [
      has ? [act("upload", "Use my own picture"), own.onClick] : [run.label, () => (run.href ? L.ctx.navigate(run.href) : run.onClick())],
      i > 0 ? [act("move_earlier"), step("earlier")] : null,
      i >= 0 && i < row.length - 1 ? [act("move_later"), step("later")] : null,
      [act("ask"), () => L.ctx.discuss(key, titleOf(key), { mode: "do", text: `Change this shot: ` })],
      [byAi(act("check", "Check what it needs"), { reads: true }), () => L.ctx.discuss(key, titleOf(key), { mode: "review", send: true, text: `List what shot ${shot.short} of ${sc.id} still needs before its take: facts only.` })],
      has ? reviewItem(L.ctx, key, `the picture of ${titleOf(key)}`) : null,
      undoItem(L.ctx, key, titleOf(key)),
      activityItem(L.ctx, key, titleOf(key)),
      copyItem(L.ctx, { op: "shot.copy", scene: sc.id, id: shot.id }, (id) => at(L, sc.id, id)),
      removeItem(L.ctx, "shot", key, { op: "shot.remove", scene: sc.id, id: shot.id }, at(L, sc.id))],
  });
}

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

// ----------------------------------------------------------------------------- the scene rehearsed, or the whole film
function paintRehearsal(L, sc, of) {
  const whole = of === "film";
  L.ctx.setFocus(whole ? { view: "story", label: "the rehearsal of the whole film" } : { view: "story", label: `the rehearsal of ${sc.id}`, thread: `scene:${sc.id}` });
  if (!L.stage) {
    const holds = (id) => L.scenes.find((x) => x.shots.some((s) => s.id === id));
    const stage = rehearsal({
      ctx: () => L.ctx, film: L.film, whole,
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
        if (whole) return { main: { label: act("open", "Next: Shoot"), href: go(L, "shoot") } };
        const scene = sceneNow(L);
        return { main: { label: act("open", "Next: Shoot"), href: go(L, "shoot", `scene:${scene.id}`) }, more: [reelItem(L), ...paidRuns(L, scene).map((j) => [byAi(act("rehearse", `Rehearse ${numberOf(`job:${j.id}`)} in H3`)), () => rehearseRun(L.ctx, { ...j, scene: scene.id })]), actingItem(L, scene)] };
      },
    });
    L.stage = { ...stage, of };
    L.box.hidden = true;
    L.el.appendChild(L.stage.el);
  }
  return L.stage.update(whole ? null : sc.id);
}

function endRehearsal(L) {
  L.stage.stop();
  L.stage.el.remove();
  L.stage = null;
  L.box.hidden = false;
}

/** The scene's runs that cost money: each can be seen first in H3, on this PC. */
const paidRuns = (L, sc) => arr((arr(L.ctx.data && L.ctx.data.scenes).find((s) => s.id === sc.id) || {}).jobs).filter((j) => j.on_ladder && !["h3", "own"].includes(j.target) && arr(j.shots).length);

const actingItem = (L, sc) => (sc.shots.length ? [act("write_ai", `Have ${ai()} work out the acting`), () => askActing(L, sc, sc.shots)] : null);

// ----------------------------------------------------------------------------- the scene itself
const addedIn = (L, sc) => ({ scope: sc.id, kind: "beats", v: sc.rungs.beats.v, seen: sc.rungs.beats.seen, items: arr(sc.assumed), marked: sc.beats.filter((b) => b.added).length, what: "the beats", onDone: () => again(L) });

function beatsTable(L, sc) {
  const shotsOf = (n) => sc.shots.filter((s) => arr(s.beats).includes(n));
  const link = (s) => h("div", {}, ref(`shot:${s.id}`, at(L, sc.id, s.id)));
  const loose = sc.shots.filter((s) => !arr(s.beats).some((n) => sc.beats.some((b) => b.n === n)));
  if (!sc.beats.length && !sc.shots.length) return h("p", { class: "muted" }, "No beats yet. A beat is one thing the audience learns; each shot shows one or more of them.");
  return [sc.beats.length ? h("h2", {}, "Its beats, and the shot that shows each") : null,
    sc.beats.length ? h("table", { class: "rows st-beats" }, h("tbody", {}, sc.beats.map((b) => {
      const s = shotsOf(b.n);
      const v = sc.rungs.beats;
      const words = v ? control(L.ctx, { key: `beat${b.n}`, item: `scene:${sc.id}`, label: `Beat ${b.n}`, kind: "area", value: b.text || "", said: `Beat ${b.n} is changed.`,
        body: (text) => ({ op: "beat.set", scope: sc.id, kind: "beats", v: v.v, base: v.seen, n: b.n, text }) }) : b.text || "";
      return h("tr", {}, h("td", { class: "st-n" }, `${b.n}.`), h("td", {}, words, b.added ? h("div", { class: "asm-mark" }, "AI added this.") : null), h("td", {}, s.length ? s.map(link)
        : button(act("new", "New shot for it"), { small: true, onClick: () => addShot(L.ctx, sc, {}, b.n) })),
        h("td", {}, sc.rungs.beats ? moreMenu(`beat ${b.n}`, [[act("new", "New beat after it"), () => addBeat(L.ctx, sc, b.n)], s.length ? [act("new", "New shot for it"), () => addShot(L.ctx, sc, { after: s[s.length - 1].id }, b.n)] : null,
          b.n > sc.beats[0].n ? [act("move_earlier"), () => moveBeat(L.ctx, sc, b.n, "earlier")] : null, b.n < sc.beats[sc.beats.length - 1].n ? [act("move_later"), () => moveBeat(L.ctx, sc, b.n, "later")] : null, [act("remove", "Remove this beat"), () => removeBeat(L.ctx, sc, b.n)]]) : null));
    }))) : null,
    loose.length ? [h("h2", {}, sc.beats.length ? "Shots that show no beat" : "Its shots"), h("table", { class: "rows" }, h("tbody", {}, loose.map((s) => h("tr", {}, h("td", {}, link(s)), h("td", { class: "muted" }, s.action || "")))))] : null];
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
    const write = words ? button(act("write", v ? "Edit" : "Write it"), { small: true, onClick: () => openTextForm(L.ctx, sc.id, kind, { start: (sc.starts || {})[kind], textUrl: file ? file.text_url : null, version: v ? `${label.toLowerCase()} ${v.v}` : null }) }) : null;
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
  const jobs = arr((arr(L.ctx.data && L.ctx.data.scenes).find((s) => s.id === sc.id) || {}).jobs).filter((j) => j.on_ladder !== false);
  const bare = sc.shots.filter((s) => !s.job);
  L.ctx.setFocus({ view: "story", label: `the scene ${sc.id}`, thread: key });
  const places = arr(L.model && L.model.locations).map((x) => x.name);
  redraw(L.box, [sc, places, f.has_script, f.has_story, known(key), jobs.map((j) => known(`job:${j.id}`)), sc.shots.map((s) => known(`shot:${s.id}`)), sc.beats.map((b) => known(`beat:${sc.id}/${b.n}`))], () => columns(
    h("div", {}, beatsTable(L, sc),
      sc.beats_problem ? h("p", { class: "small muted" }, `The beats could not be read: ${sc.beats_problem}`) : null,
      sc.plan_problem ? h("p", { class: "small muted" }, `The plan could not be read: ${sc.plan_problem}`) : null,
      sc.rungs.beats ? assumedCard(L.ctx, addedIn(L, sc)) : null,
      sc.history.length ? fold(L, `old:${sc.id}`, `${sc.history.length} earlier ${sc.history.length === 1 ? "shot" : "shots"}`, h("div", { class: "row wrap" }, sc.history.map((s) => h("a", { class: "chip", href: at(L, sc.id, s.id) }, s.name || numberOf(`shot:${s.id}`) || "A shot", s.action ? `: ${s.action.slice(0, 50)}` : "")))) : null),
    h("div", {},
      nameHead(L.ctx, key, (name) => ({ op: "scene.set", sid: sc.id, name })),
      links([LINKS.scene.script, [f.has_script ? [sign("script", "The script"), go(L, "script")] : f.has_story ? [sign("idea", "The idea"), go(L, "idea")] : null]],
        [LINKS.scene.shot, [refList(sc.shots.map((s) => `shot:${s.id}`), (k) => at(L, sc.id, k.slice(5)))], "no shots yet"],
        [LINKS.scene.job, refList(jobs.map((j) => `job:${j.id}`), (k) => go(L, "shoot", k.slice(4))), sc.shots.length ? "no run yet" : ""],
        [LINKS.scene.cut, [sc.shots.length ? [sign("cut", "The cut"), go(L, "cut", sc.id)] : null]]),
      props(L.ctx, key, [...sc.facts].sort((a, b) => (b.key === "location") - (a.key === "location")).flatMap((x) => [{ key: x.key, label: x.label, ...(x.key === "location" ? { kind: "select", options: [["", "None"], ...places.map((p) => [p, p])] } : { kind: "area" }), value: x.value, by: x.by, body: (v) => ({ op: "scene.set", sid: sc.id, [x.key]: v }) }, ...(x.key === "location" ? sceneLooks(sc) : [])])),
      whoKey(sc.facts.some((x) => x.value && x.by === "ai")),
      continuityBlock(L.ctx, sc, { open: L.open, film: L.film, hasText: !!f.has_script }),
      fold(L, "texts", "Its texts and guides", textsOf(L, sc)))));
  const span = sc.shots.reduce((m, s) => Math.max(m, s.range_s ? s.range_s[1] : 0), 0);
  const draft = (label, name) => ({ label: act("write_ai", label), title: `${ai()} writes a first draft; you change what you like. Nothing is started.`, onClick: () => askDraft(L.ctx, name, sc.id) });
  const byHand = (label, kind) => ({ label: act("write", label), onClick: () => openTextForm(L.ctx, sc.id, kind, { start: (sc.starts || {})[kind] }) });
  const add = { label: act("new", "New shot"), onClick: () => addShot(L.ctx, sc) };
  let main, others = [add];
  if (!sc.beats.length && !sc.shots.length) {
    main = f.has_script || f.has_story ? draft(`Have ${ai()} write the beats`, "beats-from-script") : { label: act("write_ai", `Have ${ai()} write the beats`), onClick: () => L.ctx.discuss(`rung:${sc.id}/beats`, "the beats", { mode: "revise", send: true, text: `Write the purpose card and the beats list for ${sc.id}.` }) };
    others = [byHand("Write them myself", "beats"), add];
  } else if (!sc.shots.length) main = draft(`Have ${ai()} plan the shots`, "plan-from-beats");
  else if (bare.length === sc.shots.length) {
    main = draft(`Have ${ai()} draft the run`, "scenes-to-prompt");
    others = [add, { label: act("new", "New run"), onClick: () => openJobAdd(L.ctx, sc.id, (jid) => L.ctx.navigate(go(L, "shoot", jid)), bare.map((s) => s.id)) }];
  } else main = { label: act("open", "Next: Shoot"), href: go(L, "shoot", `scene:${sc.id}`) };
  if (span > 0) others = [...others, { label: act("rehearse"), title: "Watch the scene's pictures at their lengths, with the lines read out, and change the timing. Nothing is rendered.", href: at(L, sc.id, "rehearse") }].slice(-2);
  const all = main.label.icon === "claude" && !sc.shots.length ? boardPress(L.ctx, `Have ${ai()} finish the storyboard`) : null;
  const only = all && [act("write_ai", wordsOf(main.label).replace(`Have ${ai()}`, `Have ${ai()} only`)), main.onClick];
  if (all) main = all;
  const place = L.scenes.indexOf(sc);
  const order = (to) => () => write(L, { op: "scene.set", sid: sc.id, order: to.order }, "Moved."); // the tool puts the others behind it
  setBar({
    state: sc.shots.length ? `${sc.shots.length} ${sc.shots.length === 1 ? "shot" : "shots"}, ${num(span)} s` : "", main, others, what: titleOf(key),
    more: [only, actingItem(L, sc), reelItem(L),
      others.includes(add) || !sc.shots.length ? null : [add.label, add.onClick],
      [act("ask"), () => L.ctx.discuss(key, titleOf(key), { mode: "do", text: "Change this scene: " })],
      sc.contact && sc.contact.exists ? [act("open", "Open the contact sheet"), () => openFile(sc.contact, L.project)] : null,
      [act("remind"), () => openFlagAdd(L.ctx, key)],
      place > 0 && L.scenes[place - 1].order !== undefined ? [act("move_earlier"), order(L.scenes[place - 1])] : null,
      undoItem(L.ctx, key, titleOf(key)), activityItem(L.ctx, key, titleOf(key)),
      copyItem(L.ctx, { op: "scene.copy", sid: sc.id }, (sid) => at(L, sid)),
      removeItem(L.ctx, "scene", key, { op: "scene.remove", sid: sc.id }, go(L, "storyboard"), spentStays(jobs.flatMap((j) => arr(j.takes))))],
  });
}

// ----------------------------------------------------------------------------- the view
export default {
  async mount(el, ctx) {
    el.classList.add("framed");
    const box = h("div", { class: "stage" }, h("div", { class: "muted st-wait" }, spinner(), " Loading the storyboard..."));
    el.appendChild(box);
    const L = { el, box, project: ctx.project, film: ctx.film, ctx, scenes: null, model: null, req: 0, open: new Set(), pic: new Map(), reports: null };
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
    if (L.scenes && !(L.stage && (L.ctx.params[1] === "rehearse" || isReel(L.ctx.params)))) paint(L); // the thing that was chosen shows at once; what it holds is read again after
    await refresh(L);
  },

  unmount() {
    if (live && live.stage) endRehearsal(live);
    live = null;
  },
};
