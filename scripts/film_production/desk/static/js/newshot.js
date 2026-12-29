// barsheet: a shot comes into a scene with one press: after another one (those behind it move along), or into a hole in
// the scene's time. It opens at once, and what it is is said there. Its picture is made with the world's picture model, or is the director's own file.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, toast, errorText, modal, overlayOpen, Told } from "./ui.js";
import { afterSave, note, carryNote } from "./bar.js";
import { stepHref } from "./nav.js";
import { openRun } from "./runs.js";
import { askDraft } from "./routines.js";
import { firstMaker, worldMaker } from "./forms.js";
import { titleOf, setNames } from "./names.js";
import { sizeWords } from "./words.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** scene: of the storyboard. where: {after: shot id} | {a, b} (a hole) | nothing: the end; beat: the one it is for. open(id): what a page that
    shows shots itself does with the new one; without it the shot opens on Storyboard. */
export async function addShot(ctx, scene, where = {}, beat = null, open = null) {
  if (adding) return; // one press, one shot
  adding = true;
  note("Adding a shot...");
  try {
    const { next } = await api.model(ctx.project, ctx.film);
    const id = next.shots[scene.id];
    const timed = arr(scene.shots).filter((s) => arr(s.range_s).length === 2).sort((p, q) => p.range_s[0] - q.range_s[0]);
    const last = timed[timed.length - 1];
    const at = where.a !== undefined ? { range: [where.a, where.b] } : where.after ? { after: where.after } : last ? { after: last.id } : { range: [0, 2] };
    const res = await api.set(ctx.project, { op: "shot.add", scene: scene.id, id, ...at, ...(beat === null ? {} : { beats: String(beat) }) });
    afterSave(ctx, res, "Shot added.", open ? {} : { after: () => ctx.navigate(stepHref(ctx.project, ctx.film, "storyboard", scene.id)) });
    if (open) {
      open(id);
      return void await ctx.refreshAll();
    }
    await ctx.refreshProject();
    carryNote();
    ctx.navigate(`${stepHref(ctx.project, ctx.film, "storyboard", scene.id)}/${encodeURIComponent(id)}`);
  } catch (e) {
    note(null);
    toast(errorText(e), "error");
  } finally {
    adding = false;
  }
}
let adding = false;

/** Whether a tag is the mark of the shot a picture is made for, not a word of the director's. */
export const ofShot = (tag) => /^shot-/.test(tag);
const tagOf = (shot) => `shot-${shot.id.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`.slice(0, 32);

/** The wanted picture that was begun for a shot and is not made yet, of the world's library. */
const begun = (library, shot) => arr(library).find((e) => e.to_make && arr(e.tags).includes(tagOf(shot))) || null;

/** What a shot's picture shows, from its own properties. */
const looksLike = (shot) => [[sizeWords(shot.size), shot.lens ? `${shot.lens} mm` : "", shot.height ? `camera ${shot.height}` : ""].filter(Boolean).join(", "), shot.action, shot.staging].filter(Boolean).join(". ").replace(/\.\./g, ".");

/** And who and where it is, as the world describes them: what the prompt starts from. */
function firstWords(shot, scene) {
  const said = (kind, names) => arr(names).map((n) => arr(scene.looks).find((x) => x.kind === kind && x.name === n)).filter((x) => x && x.words).map((x) => `${x.name}: ${x.words}`);
  return [looksLike(shot), ...said("cast", shot.cast), ...said("location", shot.place ? [shot.place] : []), ...said("prop", shot.props)].filter(Boolean).map((x) => x.trim().replace(/([^.!?])$/, "$1.")).join("\n");
}

/** Make a shot's picture with the world's model, or on this PC when that one is used by hand: its prompt is shown and can be typed over, or Claude fills in what it leaves out.
    Nothing is kept of it until one of those is pressed; when the picture is there it is the shot's own. */
export async function makePicture(ctx, scene, shot) {
  let model;
  try {
    model = await api.model(ctx.project, ctx.film);
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  const maker = ((m) => (m && m.how !== "hand" ? m : firstMaker(model, "local")))(worldMaker(model));
  const about = looksLike(shot);
  let e = begun(model.library, shot);
  const start = e && e.about === about && e.prompt ? e.prompt : firstWords(shot, scene); // begun before the shot was changed: from the start
  const area = h("textarea", { class: "textarea", rows: 11, attrs: { "aria-label": "What the picture shows" } });
  area.value = start;
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });

  /** The picture as an entry with this prompt; its id. */
  async function kept() {
    const words = area.value.trim();
    if (!words) throw new Told("Say what the picture shows.");
    const who = { cast: shot.cast, locations: shot.place ? [shot.place] : [], ...(arr(shot.props).length ? { props: shot.props } : {}) };
    if (!e) {
      const res = await api.set(ctx.project, { op: "ref.want", kind: "image", about, prompt: words, tags: ["storyboard", tagOf(shot)], ...who, scenes: [scene.id], route: maker.route });
      setNames(res.names);
      e = { id: String(res.change.item).replace(/^library:/, ""), about, prompt: words };
    } else if (e.about !== about || e.prompt !== words) {
      await api.set(ctx.project, { op: "ref.set", id: e.id, about, prompt: words, ...who });
      e = { ...e, about, prompt: words };
    }
    return e.id;
  }
  const press = (go) => async () => {
    problem.textContent = "";
    try {
      const id = await kept();
      m.close();
      go(id);
    } catch (err) {
      problem.textContent = errorText(err);
    }
  };
  const make = press((id) => openRun(ctx, { kind: "still", item: id, press: true, label: titleOf(`shot:${shot.id}`), title: act("generate_picture").words, told: async () => {
    try {
      const now = arr((await api.model(ctx.project, ctx.film)).library).find((x) => x.id === id);
      if (now && now.path) await api.boardAdd(ctx.project, { shot: shot.id, file: now.path });
      note("The picture is made. It is this shot's now.");
    } catch (err) {
      toast(errorText(err), "error");
    }
    ctx.refreshAll().catch(() => {});
  } }));
  const fill = press((id) => {
    const from = location.hash;
    const was = e.prompt;
    const again = async (tries) => { // back to the prompt when Claude has written it, if they are still here
      const now = arr((await api.model(ctx.project, ctx.film).catch(() => ({}))).library).find((x) => x.id === id);
      if (location.hash !== from || overlayOpen()) return;
      if (now && now.prompt !== was) makePicture(ctx, scene, shot);
      else if (tries) ctx.afterTurn(() => again(tries - 1)); // another turn ended first
    };
    ctx.afterTurn(() => again(2));
    askDraft(ctx, "krea-prompt", id, { stay: true });
  });
  const m = modal({ title: act("generate_picture").words, wide: true,
    body: [h("p", { class: "muted" }, `This is what the picture is made from. Change anything, or have ${ai()} fill in what is not said, such as the light, the clothes and the background.`), area, problem],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("write_ai", `Have ${ai()} Fill the Gaps`), onClick: () => fill() }, { label: act("generate_picture"), kind: "primary", onClick: () => make() }] });
  area.focus();
  area.setSelectionRange(0, 0);
  area.scrollTop = 0;
}

/** A file of the director's as a shot's picture. */
export async function ownPicture(ctx, shot, file) {
  if (!/\.(png|jpe?g|webp|gif)$/i.test(file.name)) return void toast("Choose a picture file: png, jpg, webp or gif.", "error");
  note(`Sending ${file.name}...`);
  try {
    const up = await api.upload(ctx.project, file);
    await api.boardAdd(ctx.project, { shot: shot.id, file: up.file.path });
    note("It is this shot's picture now.");
  } catch (e) {
    note(null);
    toast(errorText(e), "error");
  }
  ctx.refreshAll().catch(() => {});
}

/** The file chooser, then `take(file)`. */
export function chooseFile(accept, take) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = accept;
  input.addEventListener("change", () => { if (input.files[0]) take(input.files[0]); });
  input.click();
}
export const PICTURES = ".png,.jpg,.jpeg,.webp,.gif";
