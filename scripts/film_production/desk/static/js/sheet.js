// barsheet: what stands around the strip on a film's home (views/film.js; the strip itself is rehearse.js): the panel beside the picture, which
// says what the film still needs, or the shot that is chosen; the ways to begin, shown while no shot has a time; and Tap Tempo.

import { roughStillsPress } from "./roughstills.js";
import { act, sign, face } from "./icons.js";
import { h, button, errorText, toast } from "./ui.js";
import { titleOf } from "./names.js";
import { isIn, stateWords, whyOf } from "./kinds.js";
import { openSceneAdd } from "./forms.js";
import { openClipFilm } from "./clipfilm.js";
import { addShot, makePicture } from "./newshot.js";
import { carriesFiles } from "./song.js";
import { stepHref } from "./nav.js";
import { volume, inDb } from "./volume.js";
import { addTake, filesOf } from "./views/storyboard.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const count = (n, one, more) => `${n} ${n === 1 ? one : more}`;

/** "Generate Rough Stills", one press for a rough picture of every shot of the film that has none: in the panel while nothing is chosen, and on the card "Then Play". */
function roughStills(ctx, film) {
  const press = roughStillsPress(ctx, film);
  return press && button(press.label, { small: true, disabled: press.disabled, title: press.title, onClick: press.onClick });
}

const shotsOf = (B) => B.scenes.flatMap((scene) => scene.shots.map((shot) => ({ scene, shot })));
const bareOf = (B) => shotsOf(B).filter(({ shot }) => !filesOf(shot).length);
const pressTo = (label, href, title, click = null) => h("a", { class: "btn small", href, title, on: click ? { click } : {} }, face(label));

/** A shot at the end of a scene, chosen on the strip once it is there. */
export const addAtEnd = (B, sheet, scene) => addShot(B.ctx, scene, {}, null, sheet.choose);

/** The panel beside the picture. B: {project, film: its id, ctx, model, scenes}; at: {scene, shot}, what is chosen, or null; jobs: the film's takes. */
export function needs(B, sheet, at, jobs) {
  return at ? ofShot(B, sheet, at) : ofFilm(B, sheet, jobs);
}

function ofFilm(B, sheet, jobs) {
  const D = sheet.data();
  if (!D) return null;
  const go = (step, item) => stepHref(B.project, B.film, step, item);
  const bare = bareOf(B);
  const waits = jobs.flatMap((j) => arr(j.takes).map((t) => [j.id, t.n])).filter(([j, n]) => isIn(`take:${j}/${n}`, "waits"));
  const mute = D.lines.filter((ln) => !(ln.sound && ln.sound.exists));
  const none = B.scenes.filter((s) => !s.shots.length);
  const toShot = ({ scene, shot }) => (shot.range_s ? h("button", { type: "button", class: "linkish", on: { click: () => sheet.choose(shot.id) } }, titleOf(`shot:${shot.id}`)) : h("a", { href: `${go("storyboard", scene.id)}/${encodeURIComponent(shot.id)}` }, titleOf(`shot:${shot.id}`)));
  const listed = (nodes) => nodes.map((x, i) => [i ? ", " : "", x]);
  const row = (n, one, more, rest) => (n ? h("li", {}, h("b", {}, count(n, one, more)), rest) : null);
  const last = B.scenes[B.scenes.length - 1];
  const rows = [
    row(bare.length, "shot has no picture", "shots have no picture", [". First: ", bare[0] && toShot(bare[0])]),
    row(waits.length, "video to review", "videos to review", [". First: ", waits[0] && h("a", { href: `${go("shoot", waits[0][0])}/${waits[0][1]}` }, titleOf(`take:${waits[0].join("/")}`))]),
    row(mute.length, "line is not recorded", "lines are not recorded", [". First: ", mute[0] && h("button", { type: "button", class: "linkish", title: "Go to this moment", on: { click: () => sheet.seek(mute[0].at_s) } }, mute[0].text)]),
    row(D.untimed.length, "shot has no length yet", "shots have no length yet", [": ", listed(D.untimed.map((x) => h("a", { href: `${go("storyboard", x.scene)}/${encodeURIComponent(x.id)}` }, titleOf(`shot:${x.id}`))))]),
    row(none.length, "scene has no shot yet", "scenes have no shot yet", [": ", listed(none.map((s) => h("a", { href: go("storyboard", s.id) }, titleOf(`scene:${s.id}`))))]),
  ].filter(Boolean);
  const clock = sheet.says();
  return [h("h2", {}, "What it still needs"),
    rows.length ? h("ul", { class: "rh-list" }, rows) : h("p", { class: "muted" }, D.shots.length ? "Every shot has a picture and a length, every line is recorded, and no video waits for you." : "Its first shot."),
    h("div", { class: "row wrap bs-acts" },
      button(act("add_shot"), { small: true, disabled: !last, title: last ? `At the end of ${titleOf(`scene:${last.id}`)}` : "The film has no scene yet. Add one first.", onClick: () => addAtEnd(B, sheet, last) }),
      last ? null : button(act("add_scene"), { small: true, onClick: () => openSceneAdd(B.ctx, () => B.ctx.refreshAll()) }),
      roughStills(B.ctx, B.film)),
    clock ? [h("h2", {}, "What the clock says"), clock] : null];
}

function ofShot(B, sheet, { scene, shot }) {
  const key = `shot:${shot.id}`;
  const why = whyOf(key);
  const seen = arr((sheet.data() || {}).shots).find((s) => s.id === shot.id);
  const [job, n] = seen && seen.take ? [seen.take.job, seen.take.n] : shot.job ? [shot.job.id, null] : [];
  const go = (step, item) => stepHref(B.project, B.film, step, item);
  return [h("h2", {}, titleOf(key)),
    h("p", {}, stateWords(key) || "Nothing is known of it yet.", why && why !== stateWords(key) ? h("span", { class: "muted" }, ` ${why}`) : null),
    filesOf(shot).length ? null : h("p", { class: "muted" }, "It has no picture yet."),
    seen && seen.take ? h("div", { class: "vol-row" }, h("span", {}, "Volume of its take"), volume({ key: `take:${job}/${n}`, of: titleOf(`take:${job}/${n}`), value: seen.take.gain_db, mute: seen.take.mute,
      mixed: sheet.data().shots.some((x) => x.take && x.take.job === job && x.take.n === n && x.take.gain_db !== seen.take.gain_db),
      off: !seen.take.on_cut ? "This version is not in the cut. Mark it final first." : seen.take.mute ? "Its sound is muted in the cut. Unmute it on Cut." : "", hear: (db) => sheet.hearTake(`${job}/${n}`, db),
      save: (db) => B.setVolume({ op: "scene.cut", sid: scene.id, step: "sound", take: `${job}/${n}`, gain: db }, `${titleOf(`take:${job}/${n}`)} is at ${inDb(db)} in the cut.`) })) : null,
    h("div", { class: "row wrap bs-acts" },
      job ? pressTo(act("open_take"), `${go("shoot", job)}${n ? `/${n}` : ""}`, "The take that films it, on Shoot") : addTake(B, scene, [shot]),
      button(act("generate_picture", "Generate Rough Still"), { small: true, title: "Opens its prompt first. Nothing starts yet.", onClick: () => makePicture(B.ctx, scene, shot) }),
      button(act("add_shot"), { small: true, title: "Adds a shot after this one", onClick: () => addShot(B.ctx, scene, { after: shot.id }, null, sheet.choose) }),
      pressTo(act("open_storyboard"), `${go("storyboard", scene.id)}/${encodeURIComponent(shot.id)}`, "Its picture, notes and takes"),
      pressTo(act("open_3d"), go("blockout", scene.id), "Its scene in blocks, with this shot's camera", () => B.ctx.chose(shot.id)))];
}

/** The ways to begin, while no shot has a time. song: songBox() of this page; hasSong; toTempo(): the cursor goes to the tempo; write: the presses
    that have the script laid out as scenes and shots. */
export function startCards(B, { song, hasSong, toTempo, write }) {
  const card = (title, ...body) => h("section", { class: "bs-card" }, h("h2", {}, title), body);
  const first = card("Start From a Song", h("p", { class: "muted" }, "The strip then counts in its bars."), song.el,
    h("p", { class: "muted" }, "Then its tempo: type it at the left, or press Tap Tempo there in time with the song."),
    h("div", { class: "row wrap" }, button(sign("song", "Set the Tempo"), { small: true, disabled: !hasSong, title: hasSong ? "The cursor goes to the tempo, at the left" : "Attach the song first.", onClick: toTempo })));
  first.addEventListener("dragover", (e) => { if (carriesFiles(e)) { e.preventDefault(); first.classList.add("over"); } });
  first.addEventListener("dragleave", (e) => { if (!first.contains(e.relatedTarget)) first.classList.remove("over"); });
  first.addEventListener("drop", (e) => { first.classList.remove("over"); if (carriesFiles(e)) { e.preventDefault(); song.take([...e.dataTransfer.files]); } });
  return [first,
    card("Start From a Script", h("p", { class: "muted" }, "Its scenes and shots come from the script, each shot with a length."), h("div", { class: "row wrap" }, pressTo(act("open", "Go to the Script"), stepHref(B.project, B.film, "script")), write)),
    card("Start From a Video", h("p", { class: "muted" }, "It is cut into its shots. Keep them, as scenes and shots with their lengths, or take only its story."),
      h("div", { class: "row wrap" }, button(act("start_from_video"), { small: true, onClick: () => openClipFilm(B.ctx).catch((e) => toast(errorText(e), "error")) }))),
    card("Start From a Blockout", h("p", { class: "muted" }, "Build a scene with blocks and a camera first. Its beats and the script can be written from it later."),
      h("div", { class: "row wrap" }, pressTo(act("open", "Go to 3D Blockout"), stepHref(B.project, B.film, "blockout")))),
    card("Then Play", h("p", { class: "muted" }, "Play shows each shot for its length, reads the lines out and plays the song under them. A shot shows its video, else its picture, else its words. Nothing is rendered."),
      roughStills(B.ctx, B.film))];
}

const PAUSE_MS = 3000; // the first tap after a longer rest begins anew
/** Taps in time with a song: each call is one; from the fourth on it answers the tempo they have on average, in whole beats a minute, before that null. */
export function taps() {
  let at = [];
  return (now) => {
    if (at.length && now - at[at.length - 1] > PAUSE_MS) at = [];
    at.push(now);
    return at.length < 4 ? null : Math.round((60000 * (at.length - 1)) / (now - at[0]));
  };
}

/** set(bpm): it goes into the field; the form's own Update saves it. */
export function tapTempo(set) {
  const tap = taps();
  const said = h("span", { class: "small muted", attrs: { role: "status" } });
  let n = 0;
  let last = 0;
  return h("div", { class: "row wrap bs-tap" }, button(sign("song", "Tap Tempo"), { small: true, title: "Press it on each beat of the song. From the fourth press the tempo is in the field; Update Film saves it.", onClick: () => {
    const now = performance.now();
    n = now - last > PAUSE_MS ? 1 : n + 1;
    last = now;
    const bpm = tap(now);
    said.textContent = bpm ? `${n} taps` : `${4 - n} more`;
    if (bpm) set(bpm);
  } }), said);
}
