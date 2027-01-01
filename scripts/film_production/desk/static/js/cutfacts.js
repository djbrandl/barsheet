// barsheet: what stands beside the picture of the Cut step: the scene, or the take, shot or sound that is chosen, each with its
// own form and presses (views/cut.js).

import { LINKS } from "./schema.js";
import { api } from "./api.js";
import { h, fmt, button, attempt, modal } from "./ui.js";
import { act, sign } from "./icons.js";
import { activityItem } from "./activity.js";
import { press, afterSave, note } from "./bar.js";
import { pageForm, formPresses, unsavedOf } from "./views/film.js";
import { redraw, props, links, refList, plainHead } from "./thing.js";
import { ref, fieldOf } from "./kinds.js";
import { titleOf, known, say } from "./names.js";
import { sizeWords } from "./words.js";
import { heldKeys } from "./kept.js";
import { songBox } from "./song.js";
import { AT_MIN, AT_MAX, enc, round, lensWords, hashTo } from "./cutdata.js";
import { T, afterWrite } from "./views/cut.js";
import { gapsOf, sync, seek, paint, hearAt, heardAgain, lineHeard } from "./cutplay.js";
import { volume, inDb } from "./volume.js";
import { inUse, cutKey, renderCuts, renderBar } from "./cutbar.js";
import { renderRows } from "./cutlanes.js";

/** A press beside the thing that is chosen: always there, off with the reason while it cannot act. go: where it leads, or what it does. */
function beside(name, go, off = "", title = "") {
  const b = press({ label: act(name), kind: "small", disabled: Boolean(off), title: off || title, ...(typeof go === "string" ? { href: go } : { onClick: go }) });
  b.dataset.key = `beside:${name}`;
  return b;
}
const presses = (...all) => h("div", { class: "row wrap" }, all);
const historyOf = (mine, key, name) => { const [, open] = activityItem(mine.ctx, key, name); return beside("history", open); };

/** What is chosen on the lanes: `<kind>:<id>` (audio; job: one stretch of a run; shot: the piece of the cut that shows it), or null for the scene. */
export function select(mine, key) {
  mine.trim.flush();
  mine.selected = mine.selected === key ? null : key;
  const now = chosen(mine);
  if (now && now.kind === "shot") mine.ctx.chose(now.x.shot);
  mine.eng.look = null;
  renderRows(mine);
  renderFacts(mine);
  renderTrim(mine);
  const { side, facts } = mine.els; // what was pressed comes into view, also where the cut's own form fills the column
  side.scrollTop = mine.selected ? side.scrollTop + facts.getBoundingClientRect().top - side.getBoundingClientRect().top - 8 : 0;
  if (!mine.eng.playing) sync(mine, true);
  paint(mine);
}

/** Where in its take's file the chosen shot is at a time of the scene; null when the playhead is not on it. */
export function inTake(mine, t) {
  const s = chosen(mine);
  const x = s && s.kind === "shot" && mine.D.trims.get(s.id);
  return x && t >= s.x.start - 1e-6 && t <= s.x.end + 1e-6 ? x.in + (t - s.x.start) : null;
}

export function renderTrim(mine) {
  const s = chosen(mine);
  const x = s && s.kind === "shot" && mine.D.trims.get(s.id);
  const len = x ? mine.lens.get(x.url) : 0; // read once from the file (readLengths)
  const p = x && { shot: s.id, trim: x, len, fps: mine.D.fps, planned: s.x.planned };
  const sig = JSON.stringify(len > 0 ? p : null);
  if (mine.trimSig === sig) return;
  mine.trimSig = sig;
  mine.trim.draw(len > 0 ? p : null);
}

/** One save of a trim, and the picture where the hand left it. */
export async function saveTrim(mine, v, k, shot) {
  const at = k === "out" ? (s) => s.end - 1 / mine.D.fps : (s) => s.start;
  const how = k === "lead" ? { lead: v.lead } : k === "tail" ? { tail: v.tail } : { from: v.in, to: v.out, lead: v.lead, tail: v.tail };
  const sound = k === "lead" || k === "tail";
  const of = mine.D.shots.find((y) => y.id === shot);
  if (!of || !await arrange(mine, { step: "trim", ...pieceOf(of), ...how }, sound ? "Its sound is trimmed." : "It is trimmed.", sound)) return false;
  if (T !== mine || mine.trim.busy()) return true;
  const s = mine.D.shots.find((y) => y.id === shot);
  if (s && !mine.eng.playing) seek(mine, at(s));
  return true;
}

/** The chosen thing as the cut has it: {kind, id, x}, or null. */
export function chosen(mine) {
  if (!mine.selected || !mine.D) return null;
  const cut = mine.selected.indexOf(":");
  const [kind, id] = [mine.selected.slice(0, cut), mine.selected.slice(cut + 1)];
  const x = mine.D[{ audio: "audio", job: "jobs", shot: "shots" }[kind]].find((y) => (y.key || y.id) === id);
  return x ? { kind, id: x.id, x } : null;
}

/** A piece of the cut as the server is asked about it. One the plan's text alone has is named by its shot. */
export const pieceOf = (s) => ({ shot: s.shot, ...(s.id !== s.shot ? { piece: s.id } : {}) });

/** The shot a piece shows; when the cut has it more than once, which time this is. */
export function shotName(D, s) {
  const all = D.shots.filter((x) => x.shot === s.shot);
  return `${titleOf(`shot:${s.shot}`)}${all.length > 1 ? `, ${all.indexOf(s) + 1} of ${all.length} times` : ""}`;
}

export const span = (x) => `${fmt.tc(x.start)} to ${fmt.tc(x.end)}`;
const sayRow = (label, words) => ({ key: label, label, node: h("div", { class: "props-say" }, words) });

export function renderFacts(mine) {
  if (!mine.built || !mine.D) return;
  const D = mine.D;
  const now = chosen(mine);
  const scene = titleOf(`scene:${D.scene.id}`);
  const name = !now ? null : now.kind === "audio" ? now.x.label || "Sound" : now.kind === "shot" ? shotName(D, now.x) : now.x.take ? titleOf(`take:${now.id}/${now.x.take.n}`) : titleOf(`job:${now.id}`);
  redraw(mine.els.facts, [mine.selected, now ? [now.x, now.kind === "job" && D.shots.map((s) => [s.plays, s.sound.gainDb, s.sound.mute]), D.shots.length, D.shots.findIndex((s) => s.id === now.id), now.kind === "shot" && shotName(D, now.x)] : [D.scene, D.jobs, D.shots.length, D.byHand, D.notes, gapsOf(D, mine.source, mine.lens), D.audio.map((a) => [a.id, a.label, a.kind, a.at, a.mute, a.gainDb]), D.shots.map((s) => [s.plays, s.sound.gainDb, s.sound.mute]), D.lines.map((x) => [x.id, x.who, x.text, x.gainDb, Boolean(x.file), lineHeard(mine, x)])]], () => {
    const back = now ? button(act("back_to_scene"), { small: true, kind: "ghost", onClick: () => select(mine, mine.selected) }) : null;
    return [h("div", { class: "tl-facts-head" }, h("div", {}, plainHead(name || scene, !now ? `scene:${D.scene.id}` : now.kind === "audio" ? `audio:${D.scene.id}/${now.id}` : now.kind === "shot" ? `shot:${now.x.shot}` : now.x.take ? `take:${now.id}/${now.x.take.n}` : `job:${now.id}`)), back),
      !now ? sceneFacts(mine) : now.kind === "audio" ? soundFacts(mine, now.x) : now.kind === "shot" ? shotFacts(mine, now.x) : takeFacts(mine, now.x)];
  });
}

/** The scene: the versions that make its picture, the sounds under it, what is noted on it, and the film's cut. */
function sceneFacts(mine) {
  const D = mine.D;
  const takes = [...new Map(D.cut.filter((p) => p.take).map((p) => [`take:${p.job}/${p.take.n}`, `${hashTo(mine.project, "shoot", p.job)}/${enc(p.take.n)}`]))];
  const without = D.jobs.filter((j) => !j.take);
  const sounds = D.audio.map((a) => ref(`audio:${D.scene.id}/${a.id}`, () => select(mine, `audio:${a.id}`), a.ofFilm ? { words: "The film's song" } : {}));
  return [
    links([LINKS.scene.take, takes.map(([key, to]) => ref(key, to)), "no version yet"], [LINKS.scene.audio, sounds, "none yet"]),
    D.shots.length ? null : h("p", { class: "muted" }, "This scene has no shots yet. The cut starts from them."),
    without.length ? h("p", {}, `${without.length === 1 ? `${titleOf(`job:${without[0].id}`)} has` : `${without.length} takes have`} no version in the cut yet. `, without.some((j) => j.counts.waits) ? h("a", { class: "chip", href: hashTo(mine.project, "shoot", without.find((j) => j.counts.waits).id) }, "Choose one") : null) : null,
    gapsOf(D, mine.source, mine.lens).map((g) => h("p", {}, `${titleOf(`take:${g.job}/${g.n}`)} ends ${round(g.end - g.start, 1)} s before its shots do. The picture is empty from ${fmt.tc(g.start)}.`)),
    !D.byHand.moved && !D.byHand.trimmed.length ? null : h("p", {}, D.byHand.trimmed.length ? `You trimmed ${D.byHand.trimmed.length === 1 ? titleOf(`shot:${(D.shots.find((x) => x.id === D.byHand.trimmed[0]) || {}).shot}`) : `${D.byHand.trimmed.length} shots`}${D.byHand.moved ? ", and changed which shots play or their order" : ""}. ` : "You changed which shots play here, or their order. "),
    presses(beside("back_to_plan", () => arrange(mine, { step: "planned" }, "It plays as planned."), !D.shots.length ? "This scene has no shots yet." : D.byHand.moved || D.byHand.trimmed.length || D.byHand.off.length ? "" : "It plays as planned already.")),
    D.byHand.off.map((id) => h("p", {}, `${titleOf(`shot:${id}`)} is left out. `, button(act("put_back"), { small: true, onClick: () => arrange(mine, { step: "on", shot: id }, "It is back in the cut.") }))),
    mixer(mine),
    h("h2", {}, "Add a sound"), mine.els.sound,
    D.notes.length ? [h("h2", {}, "Notes"), D.notes.map((n) => h("div", { class: "st-note" }, button(fmt.tc(n.t), { small: true, kind: "ghost", title: "Go to this moment", onClick: () => seek(mine, n.t) }), " ", say(n.text)))] : null,
    h("h2", {}, "The whole film"), mine.els.editList, mine.watch.el];
}

function takeFacts(mine, j) {
  const D = mine.D;
  const p = D.cut.find((x) => x.job === j.id && x.take && j.take && x.take.n === j.take.n && x.start < j.end && x.end > j.start);
  const c = j.counts;
  const to = (t) => `${hashTo(mine.project, "shoot", j.id)}/${enc(t.n)}`;
  const shown = j.take || j.newest;
  return [
    presses(beside("open_take", hashTo(mine.project, "shoot", j.id)), beside("open_version", shown ? to(shown) : null, shown ? "" : "This take has no version yet.")),
    j.take ? takeVolume(mine, `${j.id}/${j.take.n}`, "Volume") : null,
    links([LINKS.take.shot, D.shots.filter((s) => s.start < j.end && s.end > j.start).map((s) => ref(`shot:${s.shot}`, () => select(mine, `shot:${s.id}`), { words: shotName(D, s) }))], [LINKS.take.job, [ref(`job:${j.id}`, hashTo(mine.project, "shoot", j.id))]]),
    props(mine.ctx, `job:${j.id}`, [
      sayRow("In the cut", p ? span(p) : "Not yet."),
      p && p.in ? sayRow(fieldOf("audio", "in").label, `${round(p.in, 2)} s`) : null,
      sayRow("Versions", [`${c.total}${c.waits ? `, ${c.waits} ${c.waits === 1 ? "waits" : "wait"} for you` : ""} `, j.newest && !(j.take && j.take.n === j.newest.n) ? ref(`take:${j.id}/${j.newest.n}`, to(j.newest)) : null]),
    ])];
}

function shotFacts(mine, s) {
  const { shots } = mine.D;
  const i = shots.findIndex((x) => x.id === s.id);
  const move = (step, said) => () => arrange(mine, { step, ...pieceOf(s) }, said);
  const alone = "On the cut alone: the storyboard and the takes keep their order";
  const on = mine.D.jobs.filter((j) => (s.plays ? s.plays.startsWith(`${j.id}/`) : s.start < j.end && s.end > j.start));
  return [presses(
    beside("move_earlier", move("earlier", "It plays earlier."), i > 0 ? "" : "It is the first shot already.", alone),
    beside("move_later", move("later", "It plays later."), i < shots.length - 1 ? "" : "It is the last shot already.", alone),
    beside("leave_out", move("off", "It is left out of the cut. Its versions stay."), shots.length > 1 ? "" : "It is the only shot in the cut.", "Out of the cut. Its versions stay."),
    beside("again", move("again", "It plays a second time, right after."), "", "It plays a second time, right after"),
    beside("choose_take", () => chooseTake(mine, s), s.takes.some((key) => key !== s.plays) ? "" : s.takes.length ? "The only version that shows this shot plays here." : "No version shows this shot yet."),
    beside("open_storyboard", hashTo(mine.project, "storyboard", mine.D.scene.id, s.shot))),
  mine.D.trims.has(s.id) ? h("p", { class: "muted" }, "Trim it above the timeline: drag its ends, or play and press Start It Here and End It Here.") : h("p", { class: "muted" }, "Once a version of it is in use, it can be trimmed here."),
    links([LINKS.shot.scene, [ref(`scene:${mine.D.scene.id}`, hashTo(mine.project, "storyboard", mine.D.scene.id))]], [LINKS.shot.job, refList([...new Set(on.map((j) => `job:${j.id}`))], (k) => hashTo(mine.project, "shoot", k.slice(4))), "no take yet"]),
    props(mine.ctx, `shot:${s.shot}`, [sayRow("Plays", s.plays ? ref(`take:${s.plays}`, takeHref(mine, s.plays)) : "No version yet."), sayRow(fieldOf("shot", "range_s").label, span(s)), s.size ? sayRow(fieldOf("shot", "size").label, sizeWords(s.size)) : null, s.lens ? sayRow("Lens", lensWords(s.lens)) : null, s.move ? sayRow(fieldOf("shot", "move").label, s.move === "HOLD" ? "Holds still" : s.move) : null]), ownFacts(mine, s)];
}

/** A shot's own sound, as the version that plays brings it: its values are one form with its own Update and Cancel. */
function ownFacts(mine, s) {
  const there = mine.D.trims.has(s.id);
  const x = ownForm(mine, s);
  const body = (r) => (v) => ({ op: "scene.cut", sid: mine.D.scene.id, step: "sound", ...pieceOf(s), [r.key]: v });
  const off = s.sound.mute;
  return [h("h2", {}, "Its own sound"),
    presses(formPresses(x, "update_sound", "sound"), beside(off ? "unmute" : "mute", () => arrange(mine, { step: "sound", ...pieceOf(s), mute: !off }, off ? "Its own sound is heard again." : "Its own sound is muted in the cut.", true), there ? "" : "No version of it is in the cut yet.", off ? "The sound of its version is heard in the cut again" : "The sound of its version is silent in the cut")),
    !there ? null : props(mine.ctx, ownKey(mine, s), [gainRow(s.sound), ...fadeRows(s.sound), muteRow(s.sound)].map((r) => ({ ...r, of: "audio", body: body(r) })), x.F),
    !there ? h("p", { class: "muted" }, "Once a version of it is in use, its sound can be changed here.") : h("p", { class: "muted" }, "In this place of the cut alone, whichever version plays. ", FADES_SAID, " Where it starts and ends is trimmed above the timeline.")];
}

/** "j1/2": its page on Shoot. */
const takeHref = (mine, key) => `${hashTo(mine.project, "shoot", key.slice(0, key.lastIndexOf("/")))}/${enc(key.slice(key.lastIndexOf("/") + 1))}`;

/** Any take whose file shows the shot, for this place in the cut alone. The one that plays is marked. */
function chooseTake(mine, s) {
  const m = modal({ title: `Which version plays for ${shotName(mine.D, s)}?`, body: h("div", { class: "col" }, s.takes.map((key) => h("div", { class: "row wrap tl-choice" },
    h("span", {}, ref(`take:${key}`, takeHref(mine, key))),
    key === s.plays ? h("span", { class: "muted" }, "Plays here now.") : button(act("use", "Use This Version"), { small: true, onClick: async () => { m.close(); await arrange(mine, { step: "take", ...pieceOf(s), take: key }, `${titleOf(`take:${key}`)} plays here now.`, true); } })))) });
}

/** What a sound's number takes, from low to high. */
const between = (low, high, places) => (v) => {
  const n = Number(v);
  if (!String(v).trim() || !Number.isFinite(n) || n < low || n > high) throw new Error(`A number from ${low} to ${high}.`);
  return round(n, places);
};
const gainRow = (a) => ({ key: "gain", kind: "num", value: round(a.gainDb, 2), parse: between(-60, 12, 2) });
const muteRow = (a) => ({ key: "mute", kind: "select", value: a.mute ? "yes" : "no", options: [["no", "No"], ["yes", "Yes"]], parse: (v) => v === "yes" });
const endRow = (a) => ({ key: "end", kind: "num", value: round(a.trimEnd, 3), parse: between(0, 3600, 3) });
const fadeRows = (a) => [{ key: "fade_in", kind: "num", value: round(a.fadeIn, 3), parse: between(0, 600, 3) }, { key: "fade_out", kind: "num", value: round(a.fadeOut, 3), parse: between(0, 600, 3) }];
const FADES_SAID = "A fade runs over the start, or the end, of what is heard.";

/** The form of the sound that is chosen. The film's song has one field here, and it is the film's. */
export function soundForm(mine, a) {
  if (a.ofFilm) return pageForm(mine.ctx, `song:${mine.film}`, "Saved. It holds for every scene.");
  const { project } = mine;
  return pageForm(mine.ctx, `audio:${mine.D.scene.id}/${a.id}`, "Saved.", { send: ({ scene, id, ...values }) => saveSound(project, scene, id, values) });
}

/** The form of a shot's own sound, for its place in the cut alone. */
const ownKey = (mine, s) => `sound:${mine.D.scene.id}/${s.id}`;
const ownForm = (mine, s) => pageForm(mine.ctx, ownKey(mine, s), "Saved. It holds whichever version plays here.");

/** Whether a sound of this scene has something changed and not saved in its form. */
export const soundUnsaved = (mine, a) => (a.ofFilm ? songUnsaved(mine) : unsavedOf(mine.project, `audio:${mine.D.scene.id}/${a.id}`).includes(`audio:${mine.D.scene.id}/${a.id}`));
const songUnsaved = (mine) => unsavedOf(mine.project, `song:${mine.film}`).includes(`song:${mine.film}`) || heldKeys(`${mine.project}|film:${mine.film}|`).some((k) => ["gain", "mute", "end", "fade_in", "fade_out"].includes(k.slice(k.lastIndexOf("|") + 1)));

/** Why nothing is made of the film now: what plays in it is changed and not saved, each by its name, those of its other scenes too. "" with nothing. */
export function unsavedWhy(mine) {
  const { D } = mine;
  const c = inUse(mine);
  if (!D || !c) return "";
  const scenes = new Set(D.scenes.map((s) => s.id));
  const sounds = unsavedOf(mine.project, "audio:").map((key) => {
    const [scene, id] = key.slice(6).split("/");
    const here = scene === D.scene.id && D.audio.find((a) => a.id === id);
    return here ? here.label || "a sound" : scene !== D.scene.id && scenes.has(scene) && known(key) ? `${titleOf(key)} in ${titleOf(`scene:${scene}`)}` : null; // one that was deleted waits for nothing
  });
  const own = unsavedOf(mine.project, "sound:").map((key) => {
    const [scene, id] = key.slice(6).split("/");
    const s = scene === D.scene.id && D.shots.find((x) => x.id === id);
    return s ? `the sound of ${shotName(D, s)}` : scene !== D.scene.id && scenes.has(scene) ? `the sound of a shot in ${titleOf(`scene:${scene}`)}` : null;
  });
  const left = [unsavedOf(mine.project, cutKey(mine, c)).includes(cutKey(mine, c)) ? c.name : null, ...sounds, ...own, D.audio.some((a) => a.ofFilm) && songUnsaved(mine) ? "the film's song" : null].filter(Boolean);
  return left.length ? `Changed and not saved: ${left.join(", ")}. Update or Cancel there first.` : "";
}

/** A form changed: what waits for it in the bar and the mark on the lanes go along. */
export function formsChanged(mine) {
  if (T !== mine || !mine.built || !mine.D || mine.unsaved === unsavedWhy(mine)) return;
  renderBar(mine);
  renderRows(mine);
  renderCuts(mine);
}

/** One sound: its values are one form with its own Update and Cancel; its start is changed also by dragging it. */
function soundFacts(mine, a) {
  const scene = mine.D.scene.id;
  const x = soundForm(mine, a);
  const update = formPresses(x, "update_sound", "sound");
  if (a.ofFilm) {
    return [presses(update, beside("replace_song", () => filmSong(mine, a).attach(), "", "Another sound file takes its place under every scene. Every shot keeps its length."),
      beside("delete_sound", null, "It is the film's song, heard under every scene. Take it off on the film's Idea page."),
      beside("place_by_hand", () => ownSong(mine, a), a.file && a.file.exists ? "" : "Its file is not on this PC.", "The song is laid on this scene alone, to move or change. The other scenes keep the film's"), beside("open_idea", hashTo(mine.project, "idea"))),
    links([LINKS.audio.song, [[sign("song", "The film's song"), hashTo(mine.project, "idea")]]]),
    props(mine.ctx, `film:${mine.film}`, [endRow(a), gainRow(a), ...fadeRows(a), muteRow(a)].map((r) => ({ ...r, of: "audio", body: (v) => ({ op: "film.set", fid: mine.film, [`song_${r.key}`]: v }) })), x.F),
    h("p", { class: "muted" }, `It runs under every scene in step. This scene starts ${fmt.tc(a.in)} into it. 0 dB is as loud as the file is, minus is quieter. It comes in and goes out once in the film, not in each scene.`)];
  }
  const line = a.fromLine && known(`line:${scene}/${a.fromLine}`) ? titleOf(`line:${scene}/${a.fromLine}`) : a.fromLine ? "A spoken line" : null;
  const key = `audio:${scene}/${a.id}`;
  const own = (r) => ({ ...r, body: (v) => ({ scene, id: a.id, [r.key]: v }) });
  return [presses(update, beside("delete_sound", () => dropSound(mine, a), "", "It is taken off the cut. The file stays."), historyOf(mine, key, a.label || "this sound")),
    links([LINKS.audio.line, [line ? ref(`line:${scene}/${a.fromLine}`, hashTo(mine.project, "script"), { words: line }) : null, a.file && a.file.url ? [sign("speaker", a.file.name || "Its file"), a.file.url] : null]]),
    a.fromLine && !a.fromCurrent ? h("p", {}, "The line's words or its voice changed since this sound was made.") : null,
    a.file && a.file.exists === false ? h("p", { class: "red" }, "Its file is not on this PC.") : null,
    props(mine.ctx, key, [
      { key: "label", kind: "text", value: a.label, parse: (v) => { if (!v) throw new Error("Give the sound a name."); return v; } },
      { key: "at", kind: "num", value: round(a.at, 3), parse: between(AT_MIN, AT_MAX, 3) },
      { key: "in", kind: "num", value: round(a.in, 3), parse: between(0, 3600, 3) },
      endRow(a),
      gainRow(a),
      ...fadeRows(a),
      muteRow(a),
    ].map(own), x.F),
    h("p", { class: "muted" }, "Seconds, and dB for the loudness: 0 is as the file is, minus is quieter. ", FADES_SAID, " On the timeline, drag it to move it, its ends to trim it and the two corners on top to fade it.")];
}

const saveSound = async (project, scene, id, values) => {
  const r = await api.audioSet(project, { scene, id, ...values });
  return { change: { n: r.n } };
};

/** One save of a sound from a press or a drag: said over the bar, with its Undo. Whether it was saved. */
export async function pressSound(mine, id, values, said, sid = mine.D.scene.id) {
  const res = await attempt(() => saveSound(mine.project, sid, id, values));
  if (!res) return false;
  afterSave(mine.ctx, res, said, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
  return true;
}

/** Mute, or Unmute: a sound that is laid here, or the film's song in every scene. */
export function muteSound(mine, a) {
  const said = a.mute ? "It is heard again." : "It is muted in the cut.";
  return a.ofFilm ? pressSong(mine, { song_mute: !a.mute }, said) : pressSound(mine, a.id, { mute: !a.mute }, said);
}

/** A volume from its slider: of a sound that is laid here or the film's song (audio), or of a take's own sound, in every shot that plays it there (take: "job/n").
    sid: the scene the slider was drawn for, which may not be the one that is open once it is saved. */
export async function saveVolume(mine, sid, { audio = null, take = null }, db) {
  const at = `is at ${inDb(db)}`;
  const ok = take ? await arrange(mine, { sid, step: "sound", take, gain: db }, `${titleOf(`take:${take}`)} ${at} in the cut.`, true)
    : audio.ofFilm ? await pressSong(mine, { song_gain: db }, `The song ${at}, in every scene.`) : await pressSound(mine, audio.id, { gain: db }, `${audio.label || "It"} ${at}.`, sid);
  if (T === mine) heardAgain(mine);
  return ok;
}

/** The volume of a spoken line: of its recording, or of the version that says it, for the time of the line. It holds in every cut. */
async function saveLine(mine, scene, x, db) {
  const res = await attempt(() => api.set(mine.project, { op: "line.set", scene, id: x.id, gain: db }));
  if (!res) return false;
  afterSave(mine.ctx, res, `\u201c${x.text}\u201d is at ${inDb(db)}.`, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
  return true;
}

/** Each line that is said in the scene, with its volume. */
function lineVolumes(mine) {
  const sid = mine.D.scene.id;
  const why = (x, heard) => (heard === "muted" ? "The version that says it is muted here. Unmute it first." : heard === "sound" ? "It is laid as a sound, which has its own volume."
    : !heard && !x.file ? "It has no recording yet: a voice of this PC reads it." : "");
  return mine.D.lines.map((x) => {
    const heard = lineHeard(mine, x);
    const who = x.who || "Somebody";
    return h("div", { class: "vol-row" }, h("span", { class: "truncate", title: `${who}: ${x.text}` }, `${who}: ${x.text}`, heard === "take" ? h("span", { class: "muted small", title: "The video holds one sound: what else is heard of it during the line goes up and down with it" }, " in the video") : null),
      volume({ key: `line:${x.id}`, of: `\u201c${x.text}\u201d`, value: x.gainDb, off: why(x, heard), hear: (db) => hearAt(mine, { line: x.id }, db), save: (db) => saveLine(mine, sid, x, db) }));
  });
}

/** The same of the film's song: it holds for every scene. */
export async function pressSong(mine, values, said) {
  const res = await attempt(() => api.set(mine.project, { op: "film.set", fid: mine.film, ...values }));
  if (!res) return false;
  afterSave(mine.ctx, res, said, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
  return true;
}

/** The shots here that play a version of a take, and how its own sound is heard: {value, mute: in all of them, mixed: not alike, count}. */
function ownOf(D, take) {
  const its = D.shots.filter((s) => s.plays === take);
  return { value: its.length ? its[0].sound.gainDb : 0, mute: its.length > 0 && its.every((s) => s.sound.mute), mixed: new Set(its.map((s) => s.sound.gainDb)).size > 1, count: its.length };
}

/** A take's own sound, up or down and off, over every shot of the scene that plays this version. */
function takeVolume(mine, take, words) {
  const own = ownOf(mine.D, take);
  const sid = mine.D.scene.id;
  return h("div", { class: "vol-row" }, h("span", {}, words, own.mixed ? h("span", { class: "muted small" }, " Its shots are not equally loud: this sets them all.") : null),
    volume({ key: `take:${take}`, of: titleOf(`take:${take}`), value: own.value, mixed: own.mixed, mute: own.mute, off: !own.count ? "This version is not in the cut yet." : own.mute ? "It is muted. Unmute it first." : "",
      hear: (db) => hearAt(mine, { take }, db), save: (db) => saveVolume(mine, sid, { take }, db) }),
    button(act(own.mute ? "unmute" : "mute"), { small: true, kind: "ghost", disabled: !own.count, onClick: () => arrange(mine, { step: "sound", take, mute: !own.mute }, own.mute ? "Its own sound is heard again." : "Its own sound is muted in the cut.", true) }));
}

/** Everything that is heard in the scene, each with its volume: the film's song, what is laid under it, the takes' own sound, and each line. */
function mixer(mine) {
  const D = mine.D;
  const takes = [...new Set(D.shots.map((s) => s.plays).filter(Boolean))];
  if (!D.audio.length && !takes.length && !D.lines.length) return null;
  return [h("h2", {}, "Volume"),
    D.audio.map((a) => h("div", { class: "vol-row" }, h("span", { class: "truncate" }, a.ofFilm ? "The film's song" : a.label || "A sound", a.ofFilm ? h("span", { class: "muted small" }, " in every scene") : null),
      volume({ key: `mix:${a.id}`, of: a.label || "the sound", value: a.gainDb, mute: a.mute, off: a.mute ? "It is muted. Unmute it first." : "", hear: (db) => hearAt(mine, { audio: a.id }, db), save: (db) => saveVolume(mine, D.scene.id, { audio: a }, db) }),
      button(act(a.mute ? "unmute" : "mute"), { small: true, kind: "ghost", onClick: () => muteSound(mine, a) }))),
    takes.map((take) => takeVolume(mine, take, ref(`take:${take}`, takeHref(mine, take)))),
    D.lines.length ? [h("h3", {}, "Lines"), lineVolumes(mine)] : null];
}

async function dropSound(mine, a) {
  const ok = await attempt(() => api.audioRemove(mine.project, { scene: mine.D.scene.id, id: a.id }));
  if (!ok) return;
  if (T === mine) mine.selected = null;
  afterSave(mine.ctx, { change: { n: ok.n } }, `${a.label || "The sound"} is off the cut. The file stays.`, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
}

/** One change of what the cut plays of its shots, with its Undo. Voices and sounds keep their moment in the picture; the song stays. */
export async function arrange(mine, how, said, still = false) {
  const res = await attempt(() => api.set(mine.project, { op: "scene.cut", sid: how.sid || mine.D.scene.id, ...how }));
  if (!res) return false;
  if (T === mine && how.step === "off") mine.selected = null;
  afterSave(mine.ctx, res, `${said}${still || !mine.D.audio.some((a) => a.kind !== "song") ? "" : how.step === "off" ? " Sounds laid under it stay." : " The sounds under the picture keep their moment."}`, { after: () => afterWrite(mine, mine.project) });
  await afterWrite(mine, mine.project);
  return true;
}

/** The film's song laid by hand on this scene alone: the other scenes keep the film's. */
/** The film's song as Idea and the film's home hold it, for the one press on it here. */
const filmSong = (mine, a) => songBox({ ctx: () => mine.ctx, film: () => mine.film, song: () => ({ label: a.label }), on: () => T === mine, after: () => afterWrite(mine, mine.project) });

async function ownSong(mine, a) {
  const ok = await attempt(() => api.audioAdd(mine.project, { scene: mine.D.scene.id, file: a.file.path, kind: "song", label: a.label, at: a.at, in: a.in }));
  if (!ok) return;
  if (T === mine) mine.selected = null;
  note("The song is this scene's own now: move it, or change it. The other scenes keep the film's.");
  await afterWrite(mine, mine.project);
}
