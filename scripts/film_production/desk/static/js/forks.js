// barsheet: a film made again as a variant of another: the words that name its parent, and the form in the parent's
// Settings that makes one (fp film fork).

import { h, toast } from "./ui.js";
import { fieldForm } from "./form.js";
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
export async function filmMade(ctx, fid, here, words) {
  const at = location.hash;
  if (here) toast(words, "ok");
  await ctx.refreshAll().catch(() => {});
  if (here && fid && location.hash === at) return ctx.navigate(stepHref(ctx.project, fid));
  if (fid) toast(h("span", {}, `${words} `, h("a", { href: stepHref(ctx.project, fid) }, "Open it")), "ok", 15000);
  else if (!here) toast(words, "ok");
  return null;
}

/** The form that makes a variant of `film`. settings: the settings form above it, whose unsaved words are not lost. */
export function variantForm(ctx, film, close, settings) {
  const form = fieldForm({
    project: ctx.project, op: "film.fork", fixed: { fid: film.id }, saveLabel: "Make the variant",
    fields: [{ key: "title", label: "Title of the variant", kind: "text", required: true, says: ["title"] }],
    values: { title: `${(film.title || film.id).slice(0, 180)} (variant)` },
    onSaved: async (res) => {
      const said = ((res && res.change && res.change.fields) || []).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean);
      const on = form.el.isConnected;
      const stay = on && settings.dirty();
      if (on && !stay) close();
      await filmMade(ctx, said && said[1], on && !stay, `${said ? `Film ${said[1]}` : "The variant"} is made${stay ? "; your unsaved settings are still here" : ""}.`);
    },
  });
  return h("div", { class: "fm-variant" },
    h("div", { class: "fm-sub" }, "Make a variant"),
    h("p", { class: "small muted" }, "A second film that starts as this one is: its idea, script, scenes, shots, lines and current jobs, with their versions and your verdicts. Changing one never changes the other. The cast, places, locks and library stay shared. Takes, spend, the budget and flags stay here; every copied job starts as a draft and its prompt waits on you."),
    form.el);
}
