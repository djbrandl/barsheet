// barsheet: a film made again as a variant of another: the words that name its parent, and the dialog of the parent's page that
// makes one (fp film fork).

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, field, toast } from "./ui.js";
import { fieldOf } from "./kinds.js";
import { smallForm } from "./forms.js";
import { stepHref } from "./nav.js";

/** "variant of <parent>", the parent a link while it is still in the world; null for a film that is no variant. */
export function variantOf(project, film) {
  const up = film && film.forked_from;
  if (!up) return null;
  return h("span", {}, "variant of ", up.gone ? `${up.title}, which is no longer in this world` : h("a", { href: stepHref(project, up.film) }, up.title));
}

/**
 * What a new film's answer does: open it, while the director is still where they pressed. here: whether they are (the
 * form is still on the page). Who went elsewhere, or closed the form, stays there and gets a line with the link.
 */
export async function filmMade(ctx, fid, here, words, step) {
  const at = location.hash;
  if (here) toast(words, "ok");
  await ctx.refreshAll().catch(() => {});
  if (here && fid && location.hash === at) return ctx.navigate(stepHref(ctx.project, fid, step));
  if (fid) toast(h("span", {}, `${words} `, h("a", { href: stepHref(ctx.project, fid) }, "Open it")), "ok", 15000);
  else if (!here) toast(words, "ok");
  return null;
}

/** The id of the film an answer says was made. */
export const madeFilm = (res) => (((res && res.change && res.change.fields) || []).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean) || [])[1];

/** The dialog that makes a variant of `film`. Where it is closed before the answer comes, the director stays where they are. */
export function openVariantAdd(ctx, film) {
  const title = h("input", { class: "input", type: "text", value: `${(film.title || film.id).slice(0, 180)} (variant)` });
  smallForm({ title: act("make_variant").words, first: title, needs: "Give the variant a title.", label: act("make_variant"), body: [
    h("p", { class: "small muted" }, "A second film that starts as this one is: its idea, script, scenes, shots, lines and current takes, with their versions and your marks. Changing one never changes the other. The cast, places, locks and library stay shared. Versions, spend, the budget and flags stay here; every copied take starts as a draft."),
    field(fieldOf("film", "title").label, title)], send: async () => {
    const res = await api.set(ctx.project, { op: "film.fork", fid: film.id, title: title.value.trim() });
    await filmMade(ctx, madeFilm(res), title.isConnected, "The variant is made.");
  } });
}
