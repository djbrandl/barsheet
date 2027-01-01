// barsheet: a film that begins with a video, one dialog. A video of the library, or one dropped here, is cut into its shots on this PC; the director says whether the film keeps
// those shots or takes only the story (clipidea.js). Kept, they stand in one list, a row for each with its picture: Gemini fills it in on the director's press, or nobody does;
// everything in it can be typed over, and one press makes the scenes, the shots with their lengths, the beats, the cast and the places, as one change (clip_shots.py).

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, lightbox, modal, spinner, toast, field } from "./ui.js";
import { afterSave, carryNote } from "./bar.js";
import { stepHref, stayer } from "./nav.js";
import { clipPick } from "./clippick.js";
import { openClipIdea } from "./clipidea.js";
import { timesIn } from "./cliplayout.js";
import { reviewPanel } from "./reviewpanel.js";
import { SIZES, MOVES } from "./words.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 3000;
const NEW = "+", NOBODY = "";
const secs = (x) => String(Math.round(x * 100) / 100);
const count = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

/** What is said of somebody by their id, {a}, with what they are called now. */
export const called = (text, names) => String(text || "").replace(/\{([a-z0-9_-]{1,20})\}/g, (all, id) => names[id] || all);

/** The rows of the list as scenes: [{...the head of its first row, shots: [row]}]. A row that is left out is in none; a scene all of whose shots are left out is none. */
export function scenesIn(rows) {
  const out = [];
  let head = null;
  for (const r of rows) {
    if (r.scene || !head) head = { ...(r.scene || {}), shots: null };
    if (r.out) continue;
    if (!head.shots) { head.shots = []; out.push(head); }
    head.shots.push(r);
  }
  return out;
}

/** What the director typed, taken along when the video is cut otherwise. was: the rows as they stood, each with what was typed in it (`typed`); shots: the new ones.
    -> [what is typed in each new one]. A shot that others were joined to has all their words, where any of them was typed; a scene that began inside it begins with the next one. */
export function carried(was, shots) {
  let left = null;
  return shots.map((s, i) => {
    const olds = was.filter((o) => { const same = shots.find((x) => Math.abs(x.from - o.from) < 0.01), mid = (o.from + o.to) / 2; return same ? same === s : s.from <= mid && mid < s.to; });
    if (!olds.length) { // a piece cut off a shot
      const whole = was.find((o) => o.from <= s.from && s.from < o.to);
      return { ...(whole && whole.out ? { out: true } : {}), ...(i && s.scene && whole && !whole.scene ? { begins: false } : {}) };
    }
    const t = {}, any = (k) => olds.some((o) => o.typed[k] !== undefined);
    for (const k of ["action", "beat"]) if (any(k)) t[k] = [...new Set(olds.map((o) => o[k].trim()).filter(Boolean))].map((x, n, all) => (n < all.length - 1 && !/[.!?]$/.test(x) ? `${x}.` : x)).join(" ");
    for (const k of ["size", "move"]) if (any(k)) t[k] = olds.find((o) => o.typed[k] !== undefined).typed[k];
    if (any("cast")) t.cast = [...new Set(olds.flatMap((o) => o.cast))];
    if (olds.every((o) => o.out)) t.out = true;
    const first = olds[0].scene ? olds[0] : left;
    left = olds.slice(1).filter((o) => o.scene).pop() || null;
    if (first) {
      if (first.typed.scene) t.scene = first.typed.scene;
      if (!s.scene) Object.assign(t, { begins: true, head: first.scene });
    } else if (s.scene && i) t.begins = false;
    return t;
  });
}

/** openClipFilm(ctx, id): a film of the world is open. id: the library video to start with, or none to choose. */
export async function openClipFilm(ctx, id = null) {
  const { project, film } = ctx;
  const S = { it: null, busy: "", error: "", panel: null, again: false, shown: "", typed: new Map(), who: {}, where: {}, seq: 0, making: false, story: false };
  const known = { cast: [], places: [] };
  const listed = h("div", {}), third = h("div", { hidden: true }), people = h("div", {});
  const go = button(act("create_scenes"), { kind: "primary", disabled: true, onClick: () => (S.story ? toStory() : make()) });
  const pick = clipPick(ctx, { id, onPick: () => look(null, true) });

  // ------------------------------------------------------------------------- what is in the list: what was read, under what the director typed
  const mine = (from) => { const k = secs(from); if (!S.typed.has(k)) S.typed.set(k, {}); return S.typed.get(k); };
  const nameOf = (which, x) => { const w = S[which][x.id]; return !w || w.to === NEW ? (w && w.name) || x.name : w.to === NOBODY ? x.name : w.to; };
  const names = () => Object.fromEntries(arr(S.it && S.it.people).map((p) => [p.id, nameOf("who", p)]));
  const goes = (which, x) => { const w = S[which][x.id]; return w ? w.to !== NOBODY : true; };

  /** Every row as it stands: the words the director typed, else those that were read. */
  function rows() {
    const all = names();
    return arr(S.it && S.it.shots).map((s) => {
      const t = mine(s.from), told = { ...(s.scene || t.head || {}), ...(t.scene || {}) };
      const own = (k) => (t[k] !== undefined ? t[k] : called(s[k], all));
      return { from: s.from, to: s.to, still: s.still, out: !!t.out, scene: t.begins === false && s.from !== S.it.shots[0].from ? null : t.begins || s.scene ? { name: called(told.name, all), purpose: called(told.purpose, all), place: told.place || null, hand: Object.keys(t.scene || {}) } : null,
        action: own("action"), beat: own("beat"), size: own("size"), move: own("move"), cast: t.cast || s.cast, hand: ["action", "size", "move", "cast"].filter((k) => t[k] !== undefined) };
    });
  }

  const sceneName = (scene) => scene.name || "Untitled";

  function stopPanel() { if (S.panel) S.panel.stop(); S.panel = null; }

  /** The chosen video as the desk has it. cuts: other times for its shots. fresh: another video. */
  async function look(cuts = null, fresh = false) {
    const clip = pick.id(), seq = ++S.seq;
    if (fresh) Object.assign(S, { it: null, typed: new Map(), who: {}, where: {}, again: false, shown: "" });
    S.error = "";
    if (!clip) { stopPanel(); return paint(); }
    if (fresh || cuts) { S.busy = cuts ? "Cutting it at these times..." : "Finding its shots. A long video takes a minute..."; paint(); }
    try {
      const it = await api.filmShots(project, clip, cuts);
      if (seq !== S.seq || !m.el.isConnected) return;
      if (S.it && JSON.stringify(S.it.bounds) !== JSON.stringify(it.bounds)) {
        const typed = carried(rows().map((r) => ({ ...r, typed: mine(r.from) })), it.shots);
        S.typed = new Map(it.shots.map((s, i) => [secs(s.from), typed[i]]));
      }
      if (S.it && it.read && (!S.it.read || S.it.read.id !== it.read.id)) { // its people and places are others, whatever their ids are
        Object.assign(S, { again: false, who: {}, where: {} });
        for (const t of S.typed.values()) {
          delete t.cast;
          for (const x of [t.scene, t.head]) if (x) delete x.place;
        }
      }
      S.it = it;
    } catch (e) {
      if (seq !== S.seq || !m.el.isConnected) return;
      S.error = errorText(e);
    }
    S.busy = "";
    paint();
  }

  // ------------------------------------------------------------------------- the page
  const keeps = (story, words, more) => h("label", { class: "cf-keep" }, h("input", { type: "radio", name: "cf-keep", checked: S.story === story, on: { change: () => { S.story = story; S.shown = ""; paint(); } } }),
    h("span", {}, h("b", {}, words), h("span", { class: "small muted" }, more)));
  const choice = h("div", { class: "cf-keeps", attrs: { role: "radiogroup", "aria-label": "What the film takes from it" } },
    keeps(false, "Keep its shots", "Its scenes and shots come into the film as they are cut, each with its length. You build them in 3D or film them from there."),
    keeps(true, "Take only its story", "Gemini reads what happens and when it turns, and a new idea is written from that. The film gets its own shots later."));

  function state() {
    const made = S.story ? null : scenesIn(rows());
    go.disabled = S.making || !pick.id() || (!S.story && (!!S.busy || !made.length));
    go.title = !pick.id() ? "Choose the video first." : S.story ? "Opens the reading of its story" : made.length ? "They come into the film as one change, with one Undo" : "Every shot is left out.";
    clear(go);
    if (S.making) add(go, spinner(), " Creating");
    else add(go, S.story ? act("go_on").words : !made.length ? act("create_scenes").words : `Create ${count(made.length, "Scene")} and ${count(made.reduce((n, x) => n + x.shots.length, 0), "Shot")}`);
  }

  function paint() {
    const { it } = S;
    state();
    third.hidden = !pick.id() || S.story;
    const now = JSON.stringify([pick.id(), S.busy, S.error, S.story, S.again, it && [it.bounds, it.why, it.read]]);
    if (now === S.shown) return;
    S.shown = now;
    clear(listed); clear(people);
    stopPanel();
    if (third.hidden) return;
    if (S.busy) return void add(listed, h("p", { class: "small muted", attrs: { role: "status" } }, spinner(), " ", S.busy));
    if (S.error) add(listed, h("div", { class: "hint red", attrs: { role: "alert" } }, S.error));
    if (!it) return;
    paintReader(it);
    paintPeople(it);
    add(listed, h("p", { class: "small muted" }, `${count(it.shots.length, "shot")} in ${secs(it.length)} s.${it.over ? ` The video has ${count(it.over, "more shot")}; ${it.most} is the most that come in at once.` : ""} Change what is wrong. A shot you leave out is not made.`),
      h("div", { class: "cf-list" }, rowEls = it.shots.map((s, i) => h("div", { class: "cf-row" }))), times(it));
    it.shots.forEach((_, i) => paintRow(i));
  }
  let rowEls = [];

  function paintReader(it) {
    if (it.read && !S.again) {
      const n = it.joined ? it.bounds.length - it.joined.length : 0;
      if (n) add(people, h("div", { class: "row wrap" }, h("span", {}, `${count(n, "of the shots is", "of the shots are")} none: only a caption, a flash or the next drawing changes in the shot before.`),
        button(act("join_shots", n === 1 ? "Join It" : "Join Them"), { small: true, title: "Each becomes part of the shot before it", onClick: () => look(it.joined) })));
      return void add(people, h("div", { class: "row wrap small" }, h("span", {}, `Filled in as Gemini read it, ${fmt.datetime(it.read.date)}.`),
        button(act("refresh", "Have It Read Again"), { small: true, kind: "ghost", onClick: () => { S.again = true; paint(); } })));
    }
    S.panel = reviewPanel(ctx, { item: `library:${it.clip}`, brief: "shots", label: `the video ${it.clip}` });
    add(people, it.why ? h("p", { class: "small warn", attrs: { role: "status" } }, it.why) : null,
      h("details", { class: "cf-reader", open: true }, h("summary", {}, "Have Gemini fill in the list"), h("p", { class: "small muted" }, "It names the scenes and the people and says what happens in each shot. Without it you write that yourself, here or later."), S.panel.el));
  }

  /** Who and where: each one Gemini saw is somebody of the cast, a new one, or left out. */
  function paintPeople(it) {
    const part = (which, list, have, words) => (list.length ? [h("div", { class: "fm-sub" }, words), list.map((x) => {
      const w = S[which][x.id] || (S[which][x.id] = { to: have.find((n) => n.toLowerCase() === x.name.toLowerCase()) || NEW, name: x.name });
      const name = h("input", { class: "input", type: "text", value: w.name, attrs: { "aria-label": `What ${x.name} is called`, maxlength: "80" }, on: { input: () => { w.name = name.value; }, change: () => repaint() } });
      const to = h("select", { class: "select", attrs: { "aria-label": `Who or what ${x.name} is` }, on: { change: () => { w.to = to.value; name.hidden = w.to !== NEW; repaint(); } } },
        h("option", { value: NEW }, which === "who" ? "New in the cast" : "A new place"), have.map((n) => h("option", { value: n }, n)), h("option", { value: NOBODY }, "Leave out"));
      to.value = w.to;
      name.hidden = w.to !== NEW;
      return h("div", { class: "cf-who" }, h("div", {}, h("b", {}, x.name), h("div", { class: "small muted" }, x.looks)), to, name);
    })] : null);
    add(people, part("who", it.people, known.cast, "Who is in it"), part("where", it.places, known.places, "Where it is"));
  }
  const repaint = () => { rowEls.forEach((_, i) => paintRow(i)); state(); };

  function paintRow(i) {
    const s = S.it.shots[i], t = mine(s.from), all = rows(), r = all[i], el = rowEls[i];
    const n = all.slice(0, i + 1).filter((x) => x.scene).length;
    clear(el);
    el.classList.toggle("out", r.out);
    el.classList.toggle("begins", !!r.scene);
    const words = (key, label, lines) => {
      const box = h(lines > 1 ? "textarea" : "input", { class: lines > 1 ? "textarea" : "input", ...(lines > 1 ? { rows: lines } : { type: "text" }), attrs: { "aria-label": `${label}, shot ${i + 1}`, placeholder: label, maxlength: "600" }, on: { input: () => { t[key] = box.value; } } });
      box.value = r[key];
      box.defaultValue = box.value;
      return box;
    };
    const choose = (key, options, label) => {
      const box = h("select", { class: "select", attrs: { "aria-label": `${label}, shot ${i + 1}` }, on: { change: () => { t[key] = box.value; } } }, h("option", { value: "" }, label), options.map(([v, w]) => h("option", { value: v }, w)));
      box.value = r[key];
      return box;
    };
    if (r.scene) {
      const head = (key, label) => {
        const box = h("input", { class: "input", type: "text", value: key === "name" ? sceneName(r.scene) : r.scene[key], attrs: { "aria-label": `${label}, scene ${n}`, placeholder: label, maxlength: key === "name" ? "80" : "300" },
          on: { input: () => { t.scene = { ...(t.scene || {}), [key]: box.value }; } } });
        return box;
      };
      const place = h("select", { class: "select", attrs: { "aria-label": `Where scene ${n} is` }, on: { change: () => { t.scene = { ...(t.scene || {}), place: place.value || null }; } } },
        h("option", { value: "" }, "No place"), S.it.places.filter((p) => goes("where", p)).map((p) => h("option", { value: p.id }, nameOf("where", p))));
      place.value = r.scene.place && [...place.options].some((o) => o.value === r.scene.place) ? r.scene.place : "";
      add(el, h("div", { class: "cf-scene" }, h("span", { class: "cf-n" }, `Scene ${n}`), head("name", "Its name"), S.it.places.length ? place : null, head("purpose", "What it changes")));
    }
    const cast = S.it.people.filter((p) => goes("who", p));
    const boxes = cast.map((p) => h("label", { class: "cf-in" }, h("input", { type: "checkbox", checked: r.cast.includes(p.id), on: { change: (e) => {
      t.cast = cast.map((x) => x.id).filter((x) => (x === p.id ? e.target.checked : (t.cast || s.cast).includes(x)));
    } } }), nameOf("who", p)));
    const stills = S.it.shots.map((x) => x.still);
    add(el, h("div", { class: "cf-shot" },
      h("button", { type: "button", class: "cl-still", attrs: { "aria-label": `The picture of shot ${i + 1}` }, on: { click: () => lightbox(stills, i) } }, h("img", { src: s.still.url, alt: "", loading: "lazy" })),
      h("div", { class: "cf-says" }, h("div", { class: "small" }, h("b", {}, `Shot ${i + 1}`), h("span", { class: "muted" }, ` ${secs(s.from)} to ${secs(s.to)} s, ${secs(s.to - s.from)} s long`)),
        r.out ? null : [words("action", "What happens", 2), words("beat", "What it tells: empty when it goes on with the beat before", 1), h("div", { class: "row wrap" }, choose("size", SIZES, "Size"), choose("move", MOVES, "Camera move"), boxes)]),
      h("div", { class: "cf-acts" },
        i ? button(act(r.scene ? "same_scene" : "scene_begins"), { small: true, kind: "ghost", onClick: () => { t.begins = !r.scene; repaint(); } }) : null,
        i ? button(act("join_shot"), { small: true, kind: "ghost", title: "It becomes part of the shot before it", onClick: () => look(S.it.bounds.filter((_, k) => k !== i)) }) : null,
        button(act(r.out ? "take_in" : "leave_out"), { small: true, kind: "ghost", onClick: () => { t.out = !r.out; repaint(); } }))));
  }

  function times(it) {
    const box = h("input", { class: "input", type: "text", value: it.bounds.map(secs).join(", "), attrs: { "aria-label": "Where its shots begin, and where the last one ends, in seconds", spellcheck: "false", "data-asks": "" } });
    const use = () => { const t = timesIn(box.value); if (!t) return void toast("Write the times in seconds, one after the other: 0, 2.4, 5.1.", "error"); look(t); };
    return h("details", { class: "cf-times" }, h("summary", {}, "Cut it otherwise"), h("p", { class: "small muted" }, "Where its shots begin and the last one ends, in seconds. A fade is not found by itself: write its time in."), h("div", { class: "row" }, box, button(act("use_times"), { small: true, onClick: use })));
  }

  // ------------------------------------------------------------------------- the press
  function toStory() { const clip = pick.id(); m.close(); openClipIdea(ctx, clip).catch((e) => toast(errorText(e), "error")); }

  async function make() {
    const { it } = S, all = rows(), scenes = scenesIn(all);
    const by = (list, which) => Object.fromEntries(arr(list).filter((x) => goes(which, x)).map((x) => [x.id, nameOf(which, x).trim()]));
    const who = by(it.people, "who"), where = by(it.places, "where");
    const fresh = (list, which) => arr(list).filter((x) => goes(which, x) && S[which][x.id].to === NEW).map((x) => ({ name: nameOf(which, x).trim(), about: x.looks }));
    const plan = { clip: it.clip, cast: fresh(it.people, "who"), places: fresh(it.places, "where"),
      scenes: scenes.map((x) => ({ name: sceneName(x), purpose: x.purpose || "", place: (x.place && where[x.place]) || null, hand: arr(x.hand).map((k) => (k === "place" ? "location" : k)),
        shots: x.shots.map((r) => ({ from: r.from, to: r.to, action: r.action, beat: r.beat, size: r.size, move: r.move, cast: r.cast.map((c) => who[c]).filter(Boolean), hand: r.hand })) })) };
    S.making = true;
    state();
    const stayed = stayer();
    try {
      const had = new Set(arr(ctx.data && ctx.data.scenes).map((x) => x.id));
      const res = await api.set(project, { op: "film.from_clip", fid: film, plan });
      m.close();
      afterSave(ctx, res, `${count(scenes.length, "scene")} with ${count(plan.scenes.reduce((k, x) => k + x.shots.length, 0), "shot")} came from ${it.clip}. 3D Blockout can lay each scene out from its stretch of the video.`);
      await ctx.refreshAll().catch(() => {});
      const { scenes: now } = await api.model(project, film);
      const first = arr(now).map((x) => x.sid).find((x) => !had.has(x));
      if (!first || !stayed()) return;
      carryNote();
      ctx.navigate(stepHref(project, film, "storyboard", first));
    } catch (e) {
      S.making = false;
      state();
      toast(errorText(e), "error");
    }
  }

  await pick.load();
  try {
    const data = await api.model(project, film);
    Object.assign(known, { cast: arr(data.cast).map((x) => x.name), places: arr(data.locations).map((x) => x.name) });
  } catch { /* everybody is new then */ }
  add(third, h("div", { class: "fm-sub" }, "3. Its scenes and shots"), people, listed);
  const m = modal({ title: "Start from a Video", wide: true, onClose: stopPanel,
    body: [h("div", { class: "fm-sub" }, "1. The video"), pick.els, h("div", { class: "fm-sub" }, "2. What the film takes from it"), choice, third], foot: [go] });
  const tick = async () => {
    if (!m.el.isConnected) return;
    if (!document.hidden && !pick.busy() && !S.busy && !S.making && S.it && S.panel && S.panel.going()) await look();
    setTimeout(tick, LOOK_MS);
  };
  await look(null, true);
  setTimeout(tick, LOOK_MS);
}
