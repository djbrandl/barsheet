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

/** The form that makes a variant of `film`. settings: the settings form above it, whose unsaved words are not lost. */
export function variantForm(ctx, film, close, settings) {
  const form = fieldForm({
    project: ctx.project, op: "film.fork", fixed: { fid: film.id }, saveLabel: "Make the variant",
    fields: [{ key: "title", label: "Title of the variant", kind: "text", required: true, says: ["title"] }],
    values: { title: `${(film.title || film.id).slice(0, 180)} (variant)` },
    onSaved: async (res) => {
      const said = ((res && res.change && res.change.fields) || []).map((f) => /^film (\S+)\./.exec(f.field || "")).find(Boolean);
      const stay = settings.dirty();
      if (!stay) close();
      toast(`${said ? `Film ${said[1]}` : "The variant"} added${stay ? "; your unsaved settings are still here" : ""}.`, "ok");
      await ctx.refreshAll().catch(() => {});
      if (said && !stay) ctx.navigate(stepHref(ctx.project, said[1]));
    },
  });
  return h("div", { class: "fm-variant" },
    h("div", { class: "fm-sub" }, "Make a variant"),
    h("p", { class: "small muted" }, "A second film that starts as this one is: its idea, script, scenes, shots, lines and current jobs, with their versions and your verdicts. Changing one never changes the other. The cast, places, locks and library stay shared. Takes, spend, the budget and flags stay here; every copied job starts as a draft and its prompt waits on you."),
    form.el);
}
