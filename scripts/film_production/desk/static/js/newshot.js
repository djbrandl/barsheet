// barsheet: a shot comes into a scene with one press: after another one (those behind it move along), or into a hole in
// the scene's time. It opens at once, and what it is is said there. Its picture is made with the world's picture model, or is the director's own file.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, toast, errorText, modal, overlayOpen, Told } from "./ui.js";
import { afterSave, note, carryNote } from "./bar.js";
import { stepHref, stayer } from "./nav.js";
import { openRun } from "./runs.js";
import { askDraft } from "./routines.js";
import { titleOf, setNames } from "./names.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** scene: of the storyboard. where: {after: shot id} | {a, b} (a hole) | nothing: the end; beat: the one it is for. open(id): what a page that
    shows shots itself does with the new one; without it the shot opens on Storyboard. */
export async function addShot(ctx, scene, where = {}, beat = null, open = null) {
  if (adding) return; // one press, one shot
  adding = true;
  const stayed = stayer();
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
    if (!stayed()) return;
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

/** Whether a picture of the library is a quick one of a shot, by its tags: a label. What stands on a shot says it of itself (`rough` on its board). */
export const isRough = (e) => arr(e.tags).includes("rough") && arr(e.tags).some(ofShot);

/** The press that makes one shot's picture: on this PC it is a rough still. */
export const pictureWords = (rough) => act("generate_picture", rough ? "Generate Rough Still" : "Generate Picture");

/** Make a shot's picture with the world's model, or on this PC when that one is used by hand: its prompt is shown and can be typed over, or Claude fills in what it leaves out.
    Nothing is kept of it until one of those is pressed; when the picture is there it is the shot's own, in place of the one it has: that is this
    press's word, given to its run alone (`shot`). Any other run that makes the wanted picture leaves a real one where it is. */
export async function makePicture(ctx, scene, shot) {
  let begun;
  try {
    begun = await api.shotPicture(ctx.project, shot.id);
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  const words = pictureWords(begun.rough);
  const area = h("textarea", { class: "textarea", rows: 11, attrs: { "aria-label": "What the picture shows" } });
  area.value = begun.prompt;
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });

  /** The picture as a wanted one with this prompt; its id. What it becomes when it comes is the server's, whatever page is open (rough_stills.py). */
  async function kept() {
    const prompt = area.value.trim();
    if (!prompt) throw new Told("Say what the picture shows.");
    const res = await api.set(ctx.project, { op: "shot.picture.want", scene: scene.id, id: shot.id, prompt });
    setNames(res.names);
    return { id: String(res.change.item).replace(/^library:/, ""), prompt };
  }
  const press = (go) => async () => {
    problem.textContent = "";
    try {
      const it = await kept();
      m.close();
      go(it);
    } catch (err) {
      problem.textContent = errorText(err);
    }
  };
  const make = press(({ id }) => openRun(ctx, { kind: "still", item: id, shot: shot.id, press: true, label: titleOf(`shot:${shot.id}`), title: words.words, told: (run) => {
    note(run.outcome);
    ctx.refreshAll().catch(() => {});
  } }));
  const fill = press(({ id, prompt }) => {
    const from = location.hash;
    const again = async (tries) => { // back to the prompt when Claude has written it, if they are still here
      const now = arr((await api.model(ctx.project, ctx.film).catch(() => ({}))).library).find((x) => x.id === id);
      if (location.hash !== from || overlayOpen()) return;
      if (now && now.prompt !== prompt) makePicture(ctx, scene, shot);
      else if (tries) ctx.afterTurn(() => again(tries - 1)); // another turn ended first
    };
    ctx.afterTurn(() => again(2));
    askDraft(ctx, "krea-prompt", id, { stay: true });
  });
  const m = modal({ title: words.words, wide: true,
    body: [h("p", { class: "muted" }, `This is what the picture is made from${begun.rough ? ", as a quick one at half the size" : ""}. ${begun.replaces ? "It replaces the shot's picture; the old one stays among its versions. " : ""}Change anything, or have ${ai()} fill in what is not said, such as the light, the clothes and the background.`), area, problem],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("write_ai", `Have ${ai()} Fill the Gaps`), onClick: () => fill() }, { label: words, kind: "primary", onClick: () => make() }] });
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
