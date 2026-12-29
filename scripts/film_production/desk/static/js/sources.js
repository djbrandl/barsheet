// barsheet: designs that belong to a real, named game, product or world: the two fields of their forms, what a card says
// of the source with its pictures, and the world page's section that lists every source (#/p/<world>/sources).

import { h, mediaThumb, openFile } from "./ui.js";
import { stepHref } from "./nav.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** A design's source pictures, in its own order: {id, file} with a file that says what is missing. */
const picturesOf = (entry, library) => arr(entry.real_refs).map((id) => {
  const e = arr(library).find((x) => x.id === id);
  return { id, file: (e && e.file) || { exists: false, kind: "image", name: e ? e.path || id : `${id}, not in the library`, path: (e && e.path) || id } };
});

function thumbs(entry, library, project) {
  const pics = picturesOf(entry, library);
  if (!pics.length) return null; // they are optional
  const files = pics.map((p) => p.file);
  return h("div", { class: "src-thumbs" }, pics.map((p) => h("div", { title: p.id },
    mediaThumb(p.file, { onClick: p.file.exists ? () => openFile(p.file, project, files) : undefined }))));
}

/** The section's content: every real source by name, its designs and their pictures. film: a film to open Assets on. */
export function sourcesBody(model, project, film) {
  if (!model) return { count: null, el: h("p", { class: "small faint" }, "The world's designs could not be read.") };
  const item = (kind, id) => (film ? stepHref(project, film, "assets", `${kind}:${id}`) : undefined);
  const all = [
    ...arr(model.cast).map((e) => ({ e, name: e.name, what: "cast member", href: item("cast", e.name) })),
    ...arr(model.locations).map((e) => ({ e, name: e.name, what: "place", href: item("place", e.name) })),
    ...arr(model.props).map((e) => ({ e, name: e.name, what: "prop", href: item("prop", e.name) })),
    ...arr(model.library).map((e) => ({ e, name: e.about ? `${e.id} ${e.about}` : e.id, what: "library entry", href: item("library", e.id) })),
  ].filter((x) => x.e.real);
  const bySource = new Map();
  for (const x of all) bySource.set(x.e.real, [...(bySource.get(x.e.real) || []), x]);
  const el = all.length
    ? [...bySource].sort(([a], [b]) => a.localeCompare(b)).map(([name, designs]) => h("div", { class: "src-group", dataset: { source: name } },
        h("h3", { class: "src-name" }, name),
        designs.map((x) => h("div", { class: "fl-row" },
          h("div", { class: "fl-row-text" }, h("a", { href: x.href }, h("b", {}, x.name)), h("span", { class: "small muted" }, x.what)),
          thumbs(x.e, model.library, project)))))
    : h("p", { class: "muted" }, "Nothing here is marked as from a real game or world. A design is marked on its own page on Assets, by its real source; its source pictures are attached there.");
  return { count: bySource.size, el };
}
