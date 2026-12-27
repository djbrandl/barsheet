// barsheet: what was looked up online, shown the same under a reply and beside the text that was written from it. The desk
// keeps it (desk/lookup.py): each question with the pages it was answered from; under a reply also what was found.

import { h } from "./ui.js";
import { icon } from "./icons.js";
import { renderRich } from "./markdown.js";

/** The site of an address; one that does not read as an address is shown as it is. */
function siteOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

const page = (s) => h("li", {}, h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", title: s.url }, s.title), " ", h("span", { class: "small faint" }, siteOf(s.url)));

function answerOf(x) {
  const found = h("div", { class: "lk-found" });
  if (x.text) renderRich(found, x.text, { blocks: [] });
  return h("div", { class: "lk-one" }, h("div", { class: "lk-question" }, x.question),
    x.why ? h("div", { class: "small warn" }, x.why) : null,
    x.text ? h("details", { class: "lk-more" }, h("summary", { class: "small" }, "What was found"), found) : null,
    x.why ? null : x.sources.length ? h("ul", { class: "lk-pages" }, x.sources.map(page)) : h("div", { class: "small muted" }, "No page could be confirmed as the source."));
}

/** The questions and their pages. */
export const lookedUpList = (rows) => h("div", { class: "lk-list" }, rows.map(answerOf));

/** Under a reply, and with a text that has little room for it (undefined: it rests on nothing looked up): one closed line that says how much was found, or that nothing was. */
export function lookedUp(rows) {
  if (!Array.isArray(rows)) return null;
  if (!rows.length) return h("div", { class: "rev-cl-line quiet" }, "Nothing was looked up online for this.");
  const pages = new Set(rows.flatMap((x) => (x.sources || []).map((s) => s.url))).size;
  const failed = rows.every((x) => x.why);
  const by = [...new Set(rows.map((x) => x.by))].join(" and ");
  return h("details", { class: "lk", open: failed }, h("summary", {}, icon("world"), failed ? "Nothing was found online" : `Looked up online by ${by}: ${pages} ${pages === 1 ? "page" : "pages"}`), lookedUpList(rows));
}
