// barsheet: the jump box (J, or "Find and go to" in the world menu). It reads what every world holds once, on opening
// (GET /api/find), and matches it here as the director types: every word typed has to be in the thing's name, kind, scene,
// film or world. Enter, or a click, goes to its page.

import { api } from "./api.js";
import { h, add, clear, modal, spinner, errorText } from "./ui.js";
import { stepHref } from "./nav.js";
import { titleOf, known, withNames } from "./names.js";
import { stateWords, mark, versionMarks } from "./kinds.js";
import { unsavedText } from "./keys.js";
import { waitTitle, textRowHref } from "./views/film.js";
import { pageOf } from "./views/waiting.js";

const SHOWN = 50;
const KINDS = { film: "Film", scene: "Scene", cast: "Character", place: "Place", prop: "Prop", shot: "Shot", job: "Take", take: "Version", version: "Version" };
const ORDER = Object.keys(KINDS);
const arr = (x) => (Array.isArray(x) ? x : []);
const enc = encodeURIComponent;

/** Where an item's page is. A cast member and a place belong to the world: they open in the film on screen, else its first. */
function hrefOf(world, x, film) {
  const at = (step, item) => stepHref(world.name, x.film, step, item);
  switch (x.kind) {
    case "film":
      return at("");
    case "scene":
      return at("storyboard", x.id);
    case "shot":
      return x.film ? `${at("storyboard", x.scene)}/${enc(x.id)}` : at("");
    case "job":
      return at("shoot", x.id);
    case "cast":
    case "place":
    case "prop":
      return stepHref(world.name, film, "assets", `${x.kind}:${x.name}`);
    case "take":
      return pageOf(world, x);
    default: { // a version: the address names it where the page can show more than the one in use
      const { kind, v } = x.review;
      if (!x.scene) return textRowHref(world.name, x, film) + (x.film || film ? `/${enc(`${kind}:${v}`)}` : "");
      return kind === "refs" ? at("assets", `rung:${x.scene}/refs@${v}`) : pageOf(world, x);
    }
  }
}

/** A version's verdict, or a version's mark. */
const stateSaid = (x, key) => (x.kind === "version" ? x.mark || "" : stateWords(key));

const plain = (s) => String(s ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const wordsOf = (s) => plain(s).split(/\s+/).map((w) => w.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "") || w).filter(Boolean);

/** Every thing the worlds hold as {kind, name, sub, href, file, world}, the open film's first, then the open world's. */
export function entriesOf(worlds, here = {}) {
  const out = [];
  for (const world of worlds) withNames(world.names, () => {
    const films = arr(world.films);
    const mine = world.name === here.project;
    const film = (mine && films.find((f) => f.id === here.film)) || films[0];
    const titles = new Map(films.map((f) => [f.id, f.title || f.id]));
    const scenes = new Map(arr(world.items).filter((x) => x.kind === "scene").map((x) => [x.id, titleOf(`scene:${x.id}`)]));
    for (const x of arr(world.items)) {
      const ruled = x.kind === "take" || x.kind === "version";
      const key = x.kind === "take" ? `take:${x.take.job}/${x.take.n}` : x.kind === "cast" ? `cast:${x.name}` : x.kind === "place" ? `location:${x.name}` : x.kind === "prop" ? `prop:${x.name}` : `${x.kind}:${x.id}`;
      const name = String(["scene", "shot", "job", "take"].includes(x.kind) && known(key) ? titleOf(key) : x.kind === "take" ? `Version ${x.take.n}` : ruled ? waitTitle(x) : x.name || x.id);
      const sub = [
        x.kind !== "scene" && x.scene ? scenes.get(x.scene) : "",
        x.kind !== "film" && films.length > 1 ? titles.get(x.film) : "",
        worlds.length > 1 ? world.title : "",
      ].filter(Boolean).join(", ");
      const is = [stateSaid(x, key), x.current ? "in use" : ""].filter(Boolean).join(" "); // found by these words, and shown as a mark
      out.push({
        kind: KINDS[x.kind], name, sub, marks: () => withNames(world.names, () => (x.kind === "version" ? versionMarks(x, x.current) : mark(key, true))), href: hrefOf(world, x, film && film.id), file: x.file || null, world: world.name,
        near: mine ? (x.film && x.film === here.film ? 0 : 1) : 2, order: ORDER.indexOf(x.kind),
        words: wordsOf(name), title: plain(name), more: `${plain(`${KINDS[x.kind]} ${sub} ${is} ${x.scene || ""} ${x.id || (x.take ? `${x.take.job} ${x.take.n}` : "")}`)}`,
      });
    }
  });
  return out.sort((a, b) => a.near - b.near || a.order - b.order);
}

/** The entries that hold every word typed, the closest name first. Nothing typed: all of them, in their order. */
export function rank(entries, query) {
  const want = wordsOf(query);
  if (!want.length) return entries;
  const whole = plain(query).trim();
  const scored = [];
  for (const e of entries) {
    const moreWords = wordsOf(e.more);
    let score = e.title === whole ? 20 : e.title.startsWith(whole) ? 4 : 0;
    const all = want.every((w) => {
      const s = e.words.includes(w) ? 8 : e.words.some((x) => x.startsWith(w)) ? 5 : e.title.includes(w) ? 3 : moreWords.includes(w) ? 2 : e.more.includes(w) ? 1 : 0;
      score += s;
      return s > 0;
    });
    if (all) scored.push([score, e]);
  }
  return scored.sort((a, b) => b[0] - a[0]).map(([, e]) => e);
}

/** here: {project, film} on screen; go(href, file, world): opens the page, and over it the file of a version it does not show. */
export function openJump(here, go) {
  let entries = null;
  let found = [];
  let on = 0;
  let closed = false;
  const input = h("input", {
    class: "input", type: "text", placeholder: "A scene, cast member, take, version...", dataset: { asks: "" },
    attrs: { role: "combobox", "aria-label": "Find", "aria-expanded": "true", "aria-controls": "jump-list", "aria-autocomplete": "list", autocomplete: "off" },
  });
  const list = h("div", { class: "jump-list", id: "jump-list", attrs: { role: "listbox", "aria-label": "Found" } });
  const count = h("p", { class: "small muted jump-count", attrs: { role: "status" } });

  const pickRow = (i) => {
    if (list.children[on]) list.children[on].setAttribute("aria-selected", "false");
    on = i;
    const row = list.children[on];
    if (!row) return input.removeAttribute("aria-activedescendant");
    row.setAttribute("aria-selected", "true");
    return input.setAttribute("aria-activedescendant", row.id);
  };
  const open = (e) => {
    m.close();
    go(e.href, e.file, e.world);
  };
  const paint = () => {
    if (!entries) return;
    found = rank(entries, input.value).slice(0, SHOWN + 1);
    const more = found.length > SHOWN;
    found = found.slice(0, SHOWN);
    clear(list);
    add(list, found.map((e, i) => h("a", {
      class: "jump-row", id: `jump-${i}`, href: e.href, tabIndex: -1, attrs: { role: "option", "aria-selected": "false" },
      on: {
        mousemove: () => { if (on !== i) pickRow(i); },
        click: (ev) => {
          if (ev.ctrlKey || ev.metaKey || ev.shiftKey) return; // the browser's own way to a new tab
          ev.preventDefault();
          open(e);
        },
      },
    }, h("span", { class: "jump-kind" }, e.kind), h("span", { class: "jump-name" }, e.name), h("span", { class: "small muted" }, e.sub), h("span", { class: "jump-marks" }, e.marks()))));
    list.scrollTop = 0;
    pickRow(0);
    count.textContent = more ? `The first ${SHOWN} are shown. Type more to narrow them.`
      : found.length ? "" : input.value.trim() ? "Nothing in any world has that name." : "There is nothing in any world yet.";
  };

  input.addEventListener("input", paint);
  input.addEventListener("keydown", (e) => {
    if (e.isComposing) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!found.length) return;
      pickRow((on + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
      list.children[on].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (!e.repeat && found[on]) open(found[on]);
    }
  });
  const problem = h("div", {});
  const m = modal({
    title: "Find and Go To",
    body: [
      input,
      unsavedText() ? h("p", { class: "small warn" }, "What you typed on this page and did not save is lost when you go.") : null,
      count, add(list, h("div", { class: "muted small" }, spinner(), " Reading the worlds...")), problem,
      h("p", { class: "small faint" }, "On a page: A marks a version final and R sets it aside, N next, P previous, J this box, / the conversation. No key acts while you type in a field."),
    ],
    onClose: () => { closed = true; },
  });
  api.find().then((d) => {
    if (closed) return;
    const worlds = arr(d.worlds);
    entries = entriesOf(worlds, here);
    const bad = worlds.filter((w) => w.error).map((w) => w.title);
    if (bad.length) add(problem, h("p", { class: "small red" }, `Could not be read, so nothing in it is listed: ${bad.join(", ")}.`));
    paint();
  }, (e) => { if (!closed) add(clear(list), h("p", { class: "red" }, errorText(e))); });
}
