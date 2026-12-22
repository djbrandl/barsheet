// Session notes: the Session notes section of the world page (#/p/<world>/sessions). Notes are pasted in; one turn finds
// films and scenes in them, ticked to be made; another drafts the change to the director's campaign file, shown beside
// the file and written only on their press.

import { api } from "./api.js";
import { h, add, clear, fmt, button, field, modal, moreMenu, spinner, errorText, reader, toast } from "./ui.js";
import { runOp, refusalView } from "./form.js";
import { openProjectFacts } from "./forms.js";
import { activityButton } from "./activity.js";
import { draftButton } from "./routines.js";
import { textRows } from "./compare.js";
import { stepHref } from "./nav.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const count = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
const typed = new Map(); // world -> {title, text}: notes typed and not yet added, kept when the dialog is closed
const unticked = new Map(); // "<world>/<notes>/<candidates>" -> Set(id): what the director took the tick from, kept while the page is open
const SHOWN = 3; // sessions listed before "Show all"

/** The body of the section: {el, reload}; it reads itself, so a long campaign file does not hold up the page. */
export function sessionsBody(ctx) {
  const project = ctx().project;
  const el = h("div", {}, h("div", { class: "muted small" }, spinner(), " Reading the session notes..."));
  let all = false;
  let seq = 0;
  let shown = ""; // what is on screen: a read that says the same leaves it alone, and what is open or picked on it

  async function reload() {
    const n = ++seq;
    let d;
    try {
      d = await api.sessions(project);
    } catch (e) {
      if (n !== seq) return;
      shown = "";
      add(clear(el), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
      return;
    }
    const now = JSON.stringify(d);
    if (n !== seq || now === shown) return;
    shown = now;
    paint(d);
  }

  function paint(d) {
    const list = arr(d.sessions);
    add(clear(el),
      list.length ? null : h("p", { class: "muted" }, "No session notes yet. Paste what happened at the table: Claude looks for films and scenes in it and drafts the change to your campaign file. Nothing is made or written until you press."),
      (all ? list : list.slice(0, SHOWN)).map((s) => session(ctx, d, s, reload)),
      list.length > SHOWN && !all ? button(`Show all ${list.length}`, { small: true, onClick: () => { all = true; paint(d); } }) : null);
  }

  reload();
  return { el, reload };
}

function session(ctx, d, s, reload) {
  const c = ctx();
  return h("article", { class: "ses", attrs: { "aria-label": `Session notes ${s.title}` } },
    h("div", { class: "ses-head" },
      h("h3", {}, s.title), h("span", { class: "small muted" }, `added ${fmt.datetime(s.date)}`),
      h("span", { class: "fl-row-acts" },
        s.notes && s.notes.text_url ? button("Read the notes", { small: true, onClick: () => reader({ title: s.title, textUrl: s.notes.text_url }) })
          : h("span", { class: "small amber" }, "The notes' file is not there."),
        activityButton(c, `session:${s.id}`, s.title),
        moreMenu(`the notes ${s.title}`, [["Remove these notes", () => removeNotes(ctx(), s)]]))),
    h("h4", { class: "ses-sub" }, "Films and scenes"), found(ctx, s, reload),
    h("h4", { class: "ses-sub" }, "Campaign file"), campaign(ctx, d, s, reload));
}

async function removeNotes(ctx, s) {
  try {
    await api.set(ctx.project, { op: "session.remove", id: s.id });
    toast("The notes are removed. Films and scenes made from them stay. Put back is under Backup.", "ok");
  } catch (e) {
    toast(errorText(e), "error");
  }
  await ctx.refreshAll().catch(() => {});
}

// ----------------------------------------------------------------------------- films and scenes
function found(ctx, s, reload) {
  const c = ctx();
  const list = arr(s.candidates);
  const wait = list.filter((x) => x.state === "waiting");
  const done = list.filter((x) => x.state === "accepted");
  const struck = list.filter((x) => x.state === "struck");
  const name = (id) => (list.find((x) => x.id === id) || {}).title || id;
  const place = (x) => (x.of ? name(x.of) : ((arr(c.data && c.data.films).find((f) => f.id === x.film) || {}).title || x.film));
  return h("div", {},
    wait.length ? waitingCard(ctx, s, wait, place, reload) : null,
    done.length ? h("ul", { class: "ses-made" }, done.map((x) => h("li", {},
      x.is === "film" ? "Film: " : "Scene: ",
      x.gone || !x.made_film ? h("span", {}, x.title) : h("a", { href: x.is === "film" ? stepHref(c.project, x.made) : stepHref(c.project, x.made_film, "storyboard", x.made) }, x.title),
      h("span", { class: "small muted" }, x.gone ? " made, and removed since" : x.is === "scene" ? ` made, in ${place(x)}` : " made")))) : null,
    struck.length ? h("details", { class: "small" }, h("summary", {}, `${struck.length} left out`),
      h("ul", { class: "ses-made" }, struck.map((x) => h("li", {}, `${x.is === "film" ? "Film" : "Scene"}: ${x.title}`)))) : null,
    wait.length ? null : h("div", { class: "row wrap" }, list.length
      ? h("span", { class: "small muted" }, "Nothing waits here.")
      : h("span", { class: "muted" }, "Nothing drafted yet."), draftButton(c, "films-from-notes", s.id, "Draft films and scenes")));
}

/** What was found, all of it ticked: one Save makes what is ticked and leaves the rest out. */
function waitingCard(ctx, s, wait, place, reload) {
  const key = `${ctx().project}/${s.id}/${wait.map((x) => x.id).join()}`;
  if (!unticked.has(key)) unticked.set(key, new Set());
  const off = unticked.get(key);
  const films = wait.filter((x) => x.is === "film");
  const inFilm = (x) => films.find((f) => f.id === x.of);
  const out = h("div", { class: "fm-out" });
  const said = h("span", { class: "small muted", attrs: { role: "status" } });
  const save = button("Save", { kind: "primary small", onClick: () => settle() });
  const words = (list) => [["film", "film"], ["scene", "scene"]].map(([is, one]) => [list.filter((x) => x.is === is).length, one])
    .filter(([n]) => n).map(([n, one]) => count(n, one)).join(" and ");
  const paints = [];
  const paint = () => {
    for (const one of paints) one();
    const on = wait.filter((x) => !off.has(x.id));
    said.textContent = `${on.length ? `Makes ${words(on)}` : "Makes nothing"}${off.size ? `, leaves ${off.size} out` : ""}. One Undo takes it back.`;
  };
  const row = (x) => {
    const box = h("input", { type: "checkbox", id: `ses-${s.id}-${x.id}` });
    box.addEventListener("change", () => {
      const move = (id) => (box.checked ? off.delete(id) : off.add(id));
      move(x.id);
      for (const y of wait) if (y.of === x.id) move(y.id); // a film's scenes go with it,
      if (box.checked && inFilm(x)) off.delete(x.of); // and a scene brings its film
      paint();
    });
    const el = h("li", { class: inFilm(x) ? "under" : "" }, box, h("div", {},
      h("label", { attrs: { for: box.id } }, `${x.is === "film" ? "Film" : "Scene"}: ${x.title}`),
      x.is === "scene" && !inFilm(x) ? h("span", { class: "small muted" }, ` in ${place(x)}`) : null,
      h("div", {}, x.about),
      x.said ? h("details", { class: "small" }, h("summary", {}, "What the notes say"), h("p", { class: "ses-said" }, x.said)) : null));
    paints.push(() => { box.checked = !off.has(x.id); el.classList.toggle("off", off.has(x.id)); });
    return el;
  };
  async function settle() {
    save.disabled = true;
    const c = ctx();
    const on = wait.filter((x) => !off.has(x.id));
    const res = await runOp(c.project, { op: "session.settle", id: s.id, accept: on.map((x) => x.id), strike: [...off] }, { host: out });
    if (await finish(c, res, reload, on.length ? `Made: ${words(on)}.` : "Nothing was made.", out)) unticked.delete(key);
    save.disabled = false;
  }
  const card = h("div", { class: "ses-found" },
    h("ul", { class: "ses-list" }, films.flatMap((f) => [row(f), ...wait.filter((x) => x.of === f.id).map(row)]),
      wait.filter((x) => x.is === "scene" && !inFilm(x)).map(row)),
    h("div", { class: "row wrap" }, save, said), out);
  paint();
  return card;
}

// ----------------------------------------------------------------------------- the campaign file
function campaign(ctx, d, s, reload) {
  const c = ctx();
  const x = s.campaign;
  const settings = button("Set its place", { small: true, onClick: () => openProjectFacts(ctx()) });
  const draft = () => draftButton(c, "campaign-from-notes", s.id, "Draft the campaign change");
  const line = (words, kind, ...more) => h("div", { class: "row wrap" }, h("span", { class: kind }, words), more);
  const past = !x ? null : x.state === "written" ? h("p", { class: "small muted" }, `Written to the campaign file ${fmt.datetime(x.at)}.`)
    : x.state === "struck" ? h("p", { class: "small muted" }, `The drafted change was struck ${fmt.datetime(x.at)}.`) : null;
  if (x && (x.state === "ready" || x.state === "blocked")) return change(ctx, s, x, draft, reload);
  if (!d.campaign_file) return h("div", {}, past, line("This world has no campaign file yet.", "muted", settings));
  if (d.file_problem) return h("div", {}, past, line(d.file_problem, "small amber", settings));
  return h("div", {}, past, line(x && x.state === "drafting" ? "A change was started and is not handed in." : x ? "No change waits here." : "No change drafted yet.", x ? "small muted" : "muted", draft()));
}

function change(ctx, s, x, draft, reload) {
  const out = h("div", { class: "fm-out" });
  const n = arr(x.rows).filter((r) => r.is !== "same").length;
  const press = async (op, words) => {
    write.disabled = strike.disabled = true;
    const c = ctx();
    const res = await runOp(c.project, { op, id: s.id, seen: x.mark }, { host: out });
    if (!await finish(c, res, reload, words, out)) write.disabled = strike.disabled = false;
  };
  const write = button("Write it to the campaign file", { kind: "primary small", onClick: () => press("session.write", "The campaign file is written.") });
  const strike = button("Strike it", { small: true, onClick: () => press("session.strike", "The change is struck. The campaign file is as it was.") });
  const blocked = x.state === "blocked";
  return h("div", {},
    blocked ? h("p", { class: "small amber" }, x.why) : null,
    x.rows.length ? [
      h("div", { class: "cmp-head small muted" }, h("span", {}, blocked ? "The file when this was drafted" : "The campaign file now"), h("span", {}, `With the change: ${n} ${n === 1 ? "line differs" : "lines differ"}`)),
      textRows(x.rows)] : h("p", { class: "small amber" }, "The drafted text cannot be shown."),
    h("div", { class: "row wrap ses-acts" }, blocked || !x.rows.length ? null : write, strike, blocked ? draft() : null,
      blocked ? null : h("span", { class: "small muted" }, "A copy of the file is kept first, and Undo puts it back.")),
    out);
}

/** After a press: the news and a fresh page; after a refusal, which stands in `out`, what holds now. */
async function finish(ctx, res, reload, words, out) {
  if (!res) {
    const why = out.innerText.trim();
    await reload();
    if (!out.isConnected && why) toast(why, "error"); // what waits here was drawn anew, and the reason went with it
    return false;
  }
  toast(words, "ok");
  await reload();
  ctx.refreshAll().catch(() => {});
  return true;
}

// ----------------------------------------------------------------------------- new notes
/** What cannot be saved is taken out as it is pasted: marks nobody sees (zero-width, soft hyphens) and control characters. */
const plain = (t) => t.replace(/\r\n?|[\v\f\u2028\u2029]/g, "\n").replace(/\p{Cf}/gu, "").replace(/(?![\n\t])\p{Cc}/gu, "");

export function openSessionAdd(ctx) {
  const project = ctx.project;
  const was = typed.get(project) || { title: "", text: "" };
  const title = h("input", { class: "input", type: "text", value: was.title, attrs: { maxlength: "200" } });
  const area = h("textarea", { class: "textarea", rows: 16, attrs: { spellcheck: "true" } });
  area.value = was.text;
  const out = h("div", {});
  let busy = false;
  const keep = () => typed.set(project, { title: title.value, text: area.value });
  title.addEventListener("input", keep);
  area.addEventListener("input", keep);
  const say = (el, words) => { add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, words)); el.focus(); };
  const submit = async () => {
    if (busy) return;
    const body = { title: plain(title.value).trim(), text: plain(area.value) };
    if (!body.title) return void say(title, "The notes need a title, such as the date of the session.");
    if (!body.text.trim()) return void say(area, "Paste the notes first.");
    busy = true;
    add(clear(out), h("div", { class: "small muted" }, spinner(), " Saving..."));
    try {
      await api.set(project, { op: "session.add", ...body });
    } catch (e) {
      busy = false;
      add(clear(out), refusalView(e));
      return;
    }
    typed.delete(project);
    m.close();
    toast("The notes are added.", "ok");
    await ctx.refreshAll().catch(() => {});
  };
  const m = modal({
    title: "Add session notes", wide: true,
    body: [
      field("Title", title, "Such as the date, or what the table called the night."),
      field("Notes", area, "They stay in this world's folder. What is typed here is kept until it is added."), out],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Add the notes", kind: "primary", onClick: () => submit() }],
  });
}
