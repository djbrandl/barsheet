// barsheet: a shot comes into a scene with one press: after another one (those behind it move along), or into a hole in
// the scene's time. It opens at once, and what it is is said there. Its picture is made on this PC, or is the director's own file.

import { api } from "./api.js";
import { toast, errorText } from "./ui.js";
import { afterSave, note } from "./bar.js";
import { stepHref } from "./nav.js";
import { openRun } from "./runs.js";
import { titleOf } from "./names.js";
import { sizeWords } from "./words.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** scene: of the storyboard. where: {after: shot id} | {a, b} (a hole) | nothing: the end; beat: the one it is for. */
export async function addShot(ctx, scene, where = {}, beat = null) {
  try {
    const { next } = await api.model(ctx.project, ctx.film);
    const id = next.shots[scene.id];
    const timed = arr(scene.shots).filter((s) => arr(s.range_s).length === 2).sort((p, q) => p.range_s[0] - q.range_s[0]);
    const last = timed[timed.length - 1];
    const at = where.a !== undefined ? { range: [where.a, where.b] } : where.after ? { after: where.after } : last ? { after: last.id } : { range: [0, 2] };
    const res = await api.set(ctx.project, { op: "shot.add", scene: scene.id, id, ...at, ...(beat === null ? {} : { beats: String(beat) }) });
    afterSave(ctx, res, "Shot added.");
    await ctx.refreshProject();
    ctx.navigate(`${stepHref(ctx.project, ctx.film, "storyboard", scene.id)}/${encodeURIComponent(id)}`);
  } catch (e) {
    toast(errorText(e), "error");
  }
}

const tagOf = (shot) => `shot-${shot.id.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`.slice(0, 32);

/** The wanted picture that was begun for a shot and is not made yet, of the world's library. */
const begun = (library, shot) => arr(library).find((e) => e.wanted && arr(e.tags).includes(tagOf(shot))) || null;

/** What a shot's picture shows, in words, from its own properties. */
const looksLike = (shot) => [[sizeWords(shot.size), shot.lens ? `${shot.lens} mm` : "", shot.height ? `camera ${shot.height}` : ""].filter(Boolean).join(", "), shot.action, shot.staging].filter(Boolean).join(". ").replace(/\.\./g, ".");

/** Make a shot's picture on this PC from what the shot says; when it is there it is the shot's own. */
export async function makePicture(ctx, scene, shot) {
  const about = looksLike(shot);
  try {
    const model = await api.model(ctx.project, ctx.film);
    let e = begun(model.library, shot);
    if (e && e.about !== about) { // the shot was changed since: its words are written again
      await api.set(ctx.project, { op: "ref.set", id: e.id, about, prompt: "", cast: shot.cast, locations: shot.location ? [shot.location] : [] });
      e = { ...e, prompt: "" };
    }
    if (!e) {
      const res = await api.set(ctx.project, { op: "ref.want", kind: "image", about, tags: ["storyboard", tagOf(shot)], cast: shot.cast, ...(shot.location ? { locations: [shot.location] } : {}), scenes: [scene.id], route: "krea2" });
      e = { id: String(res.change.item).replace(/^library:/, "") };
    }
    if (!e.prompt) await api.set(ctx.project, { op: "picture.make", id: e.id });
    openRun(ctx, { kind: "still", item: e.id, press: true, label: titleOf(`shot:${shot.id}`), title: "Make its picture", told: async () => {
      try {
        const now = arr((await api.model(ctx.project, ctx.film)).library).find((x) => x.id === e.id);
        if (now && now.path) await api.boardAdd(ctx.project, { shot: shot.id, file: now.path });
        note("The picture is made. It is this shot's now.");
      } catch (err) {
        toast(errorText(err), "error");
      }
      ctx.refreshAll().catch(() => {});
    } });
  } catch (e) {
    toast(errorText(e), "error");
  }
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
