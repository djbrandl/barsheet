// Session notes: the Session notes section of the world page (#/p/<world>/sessions). Notes are pasted in; one turn finds
// films and scenes in them, ticked to be made; another drafts the change to the director's campaign file, shown beside
// the file and written only on their press.

import { whoSelect } from "./whopick.js";
import { act, byAi, sign } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, field, modal, moreMenu, promptDialog, spinner, errorText, reader, toast } from "./ui.js";
import { runOp, refusalView } from "./form.js";
import { activityItem, toastUndo } from "./activity.js";
import { textRows } from "./compare.js";
import { pickCard } from "./pickcard.js";
import { stepHref } from "./nav.js";
import { ai, pressed } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const count = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
const typed = new Map(); // world -> {title, text}: notes typed and not yet added, kept when the dialog is closed
const SHOWN = 3; // sessions listed before "Show all"

/**
 * What the director asks Claude for, in words the server reads (NOTES_ASK there): "films", "campaign" or "both". The
 * notes go by their title; by their id too when another session has the same one.
 */
function notesAsk(ctx, s, what, sessions) {
  const from = `from the session notes "${s.title}"${arr(sessions).some((x) => x.id !== s.id && x.title === s.title) ? ` (${s.id})` : ""}`;
  const text = what === "campaign" ? `Draft the change to the campaign file ${from}.`
    : `Draft the films and scenes ${from}${what === "both" ? ", then the change to the campaign file" : ""}.`;
  ctx.discuss("project", "The world's conversation", { mode: "do", text, send: true });
}

const askButton = (ctx, s, what, sessions, words, first = true) => button(byAi(act("write_ai", words)), { kind: first ? "primary" : "", small: true,
  title: `${ai()} drafts it without asking first; nothing is made or written until you press`, onClick: () => notesAsk(ctx(), s, what, sessions) });

/** The world's campaign file, in one field: the same setting as under Name, shape and tools. */
function setCampaignFile(ctx, now) {
  promptDialog({
    title: "Campaign file", label: "Campaign file", initial: now || "", placeholder: "C:\\Notes\\campaign.md", required: !now,
    text: `The full path of your own campaign file on this PC, a .md or .txt outside this platform. ${ai()} drafts on a copy; the file is written only when you press Write.`,
    save: (v) => api.set(ctx().project, { op: "project.set", campaign_file: v }),
  }).then((v) => (v === null ? null : ctx().refreshAll().catch(() => {})));
}

/** The body of the section: {el, reload}; it reads itself, so a long campaign file does not hold up the page. */
export function sessionsBody(ctx) {
  const project = ctx().project;
  const el = h("div", {}, h("div", { class: "muted small" }, spinner(), " Reading the session notes..."));
  const fact = h("span", {}); // how many, for the section's fold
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
    fact.textContent = String(list.length);
    add(clear(el), cutShort(ctx, d, reload),
      list.length ? null : h("p", { class: "muted" }, `No session notes yet. Paste what happened at the table: ${ai()} looks for films and scenes in it and drafts the change to your campaign file. Nothing is made or written until you press.`),
      (all ? list : list.slice(0, SHOWN)).map((s) => session(ctx, d, s, reload)),
      list.length > SHOWN && !all ? button(sign("all", `Show all ${list.length}`), { small: true, onClick: () => { all = true; paint(d); } }) : null);
  }

  reload();
  return { el, fact, reload };
}

/** A write of the campaign file that did not end: what is known, and the two ways on. */
function cutShort(ctx, d, reload) {
  if (!d.cut_short) return null;
  const out = h("div", { class: "fm-out" });
  const press = async (how, words) => {
    back.disabled = leave.disabled = true;
    const c = ctx();
    if (!await finish(c, await runOp(c.project, { op: "session.mend", how }, { host: out }), reload, words, out, false)) back.disabled = leave.disabled = false;
  };
  const back = button(act("undo", "Put the text from before back"), { kind: "primary small", onClick: () => press("back", "The campaign file is as it was before.") });
  const leave = button(act("dismiss", "Leave it as it is"), { small: true, onClick: () => press("leave", "The campaign file is left as it is.") });
  return h("div", { class: "banner warn", attrs: { role: "alert" } }, h("p", {}, d.cut_short),
    h("div", { class: "row wrap" }, back, leave, h("span", { class: "small" }, "What the file holds now is kept too.")), out);
}

function session(ctx, d, s, reload) {
  const c = ctx();
  return h("article", { class: "ses", attrs: { "aria-label": `Session notes ${s.title}` } },
    h("div", { class: "ses-head" },
      h("h3", {}, s.title), h("span", { class: "small muted" }, `added ${fmt.datetime(s.date)}`),
      h("span", { class: "fl-row-acts" },
        s.notes && s.notes.text_url ? button(act("open", "Read the notes"), { small: true, onClick: () => reader({ title: s.title, textUrl: s.notes.text_url }) })
          : h("span", { class: "small warn" }, "The text of these notes is missing from the world's folder."),
        moreMenu(`the notes ${s.title}`, [[act("remove", "Remove these notes"), () => removeNotes(ctx(), s)], activityItem(c, `session:${s.id}`, s.title)]))),
    h("h4", { class: "ses-sub" }, "Films and scenes"), found(ctx, d, s, reload),
    h("h4", { class: "ses-sub" }, "Campaign file"), campaign(ctx, d, s, reload));
}

async function removeNotes(ctx, s) {
  try {
    const res = await api.set(ctx.project, { op: "session.remove", id: s.id });
    toastUndo(ctx, "The notes are removed. Films and scenes made from them stay.", { n: res.change.n });
  } catch (e) {
    toast(errorText(e), "error");
  }
  await ctx.refreshAll().catch(() => {});
}

// ----------------------------------------------------------------------------- films and scenes
function found(ctx, d, s, reload) {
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
    wait.length ? null : h("div", { class: "row wrap" }, list.length ? null : h("span", { class: "muted" }, "Nothing drafted yet."),
      askButton(ctx, s, "films", d.sessions, list.length ? "Draft films and scenes again" : "Draft films and scenes", !list.length)));
}

/** What was found: what Claude calls strong is ticked, the weaker stands below it. One Save makes what is ticked and leaves
    the rest out; "Make all" takes everything. */
function waitingCard(ctx, s, wait, place, reload) {
  const films = wait.filter((x) => x.is === "film");
  const inFilm = (x) => films.find((f) => f.id === x.of);
  const words = (list) => [["film", "film"], ["scene", "scene"]].map(([is, one]) => [list.filter((x) => x.is === is).length, one])
    .filter(([n]) => n).map(([n, one]) => count(n, one)).join(" and ");
  const isOn = (x) => (picked.has(x.id) ? picked.get(x.id) === "accept" : x.strong);
  const withAdded = (x) => picked.get(`${x.id}+`) !== "strike"; // the lines Claude added go along unless their tick is taken
  const ticked = () => wait.filter(isOn);
  const all = button(act("start", `Make all ${wait.length}`), { small: true, onClick: () => {
    for (const x of wait) picked.set(x.id, "accept");
    press();
  } });
  const { picked, paints, paint, press, foot } = pickCard({ // it holds only the ticks the director moved
    key: `${ctx().project}/${s.id}/${wait.map((x) => x.id).join()}`, none: true, save: settle, more: all,
    tell: () => {
      const out = wait.length - ticked().length;
      all.hidden = !out;
      return `${ticked().length ? `Makes ${words(ticked())}` : "Makes nothing"}${out ? `, leaves ${out} out` : ""}.`;
    },
  });
  const row = (x) => {
    const box = h("input", { type: "checkbox", id: `ses-${s.id}-${x.id}` });
    box.addEventListener("change", () => {
      const move = (id) => picked.set(id, box.checked ? "accept" : "strike");
      move(x.id);
      for (const y of wait) if (y.of === x.id) move(y.id); // a film's scenes go with it,
      if (box.checked && inFilm(x)) picked.set(x.of, "accept"); // and a scene brings its film
      paint();
    });
    const el = h("li", { class: inFilm(x) ? "under" : "" }, box, h("div", {},
      h("label", { attrs: { for: box.id } }, `${x.is === "film" ? "Film" : "Scene"}: ${x.title}`),
      x.is === "scene" && !inFilm(x) ? h("span", { class: "small muted" }, ` in ${place(x)}`) : null,
      h("div", {}, x.about),
      x.why ? h("div", { class: "small muted" }, `Why: ${x.why}`) : null,
      x.said ? h("details", { class: "small" }, h("summary", {}, "What the notes say"), h("p", { class: "ses-said" }, x.said)) : null,
      x.added ? added(x) : null));
    paints.push(() => { box.checked = isOn(x); el.classList.toggle("off", !isOn(x)); });
    return el;
  };
  function added(x) {
    const box = h("input", { type: "checkbox", id: `ses-${s.id}-${x.id}-added` });
    box.addEventListener("change", () => { picked.set(`${x.id}+`, box.checked ? "accept" : "strike"); paint(); });
    paints.push(() => { box.checked = isOn(x) && withAdded(x); box.disabled = !isOn(x); });
    return h("div", { class: "ses-added small" }, box, h("div", {},
      h("label", { attrs: { for: box.id } }, "Added by AI, not in the notes"), h("span", { class: "muted" }, ` (kept as a note on the ${x.is})`),
      h("p", { class: "ses-said" }, x.added)));
  }
  async function settle(out) {
    const c = ctx();
    const on = ticked();
    const res = await runOp(c.project, { op: "session.settle", id: s.id, accept: on.map((x) => x.id), strike: wait.filter((x) => !isOn(x)).map((x) => x.id),
      added: on.filter((x) => x.added && withAdded(x)).map((x) => x.id) }, { host: out });
    return finish(c, res, reload, on.length ? `Made: ${words(on)}.` : "Nothing was made.", out);
  }
  const rows = (strong) => [...films.filter((f) => f.strong === strong).flatMap((f) => [row(f), ...wait.filter((x) => x.of === f.id).map(row)]),
    ...wait.filter((x) => x.is === "scene" && !inFilm(x) && x.strong === strong).map(row)];
  const weaker = rows(false);
  const card = h("div", { class: "ses-found" },
    h("ul", { class: "ses-list" }, rows(true)),
    weaker.length ? [h("h5", { class: "ses-weaker" }, `Weaker, in ${ai()}'s reading`), h("ul", { class: "ses-list" }, weaker)] : null,
    foot);
  paint();
  return card;
}

// ----------------------------------------------------------------------------- the campaign file
function campaign(ctx, d, s, reload) {
  const x = s.campaign;
  const settings = button(act("upload", "Set the campaign file"), { small: true, onClick: () => setCampaignFile(ctx, d.campaign_file) });
  const draft = (words = "Draft the campaign change") => askButton(ctx, s, "campaign", d.sessions, words, !past);
  const line = (words, kind, ...more) => h("div", { class: "row wrap" }, h("span", { class: kind }, words), more);
  const past = !x ? null : x.state === "written" ? h("p", { class: "small muted" }, `Written to the campaign file ${fmt.datetime(x.at)}.`)
    : x.state === "struck" ? h("p", { class: "small muted" }, `The drafted change was struck ${fmt.datetime(x.at)}.`) : null;
  if (d.cut_short) return h("p", { class: "small muted" }, "Waits until the campaign file is put right, above.");
  if (x && (x.state === "ready" || x.state === "blocked")) return change(ctx, s, x, draft, reload);
  if (!d.campaign_file) return h("div", {}, past, line("No campaign file is set for this world.", "muted", settings));
  if (d.file_problem) return h("div", {}, past, line(d.file_problem, "small warn", settings));
  return h("div", {}, past, x && x.state !== "drafting" ? h("div", { class: "row" }, draft("Draft another change"))
    : line(x ? "A change was started and is not finished." : "Nothing drafted yet.", "muted", draft()));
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
  const write = button(act("write", "Write it to the campaign file"), { kind: "primary small", onClick: () => press("session.write", "The campaign file is written.") });
  const strike = button(act("remove", "Remove it"), { small: true, onClick: () => press("session.strike", "The change is struck. The campaign file is as it was.") });
  const blocked = x.state === "blocked";
  return h("div", {},
    blocked ? h("p", { class: "small warn" }, x.why) : null,
    x.rows.length ? [
      h("div", { class: "cmp-head small muted" }, h("span", {}, blocked ? "The file when this was drafted" : "The campaign file now"), h("span", {}, `With the change: ${n} ${n === 1 ? "line differs" : "lines differ"}`)),
      textRows(x.rows)] : h("p", { class: "small warn" }, "The drafted text cannot be shown."),
    h("div", { class: "row wrap ses-acts" }, blocked || !x.rows.length ? null : write, strike, blocked ? draft() : null,
      blocked ? null : h("span", { class: "small muted" }, "A copy of the file is kept first, and Undo puts it back.")),
    out);
}

/** After a press: the news and a fresh page; after a refusal, which stands in `out`, what holds now. */
async function finish(ctx, res, reload, words, out, undo = true) {
  if (!res) {
    const why = out.innerText.trim();
    await reload();
    if (!out.isConnected && why) toast(why, "error"); // what waits here was drawn anew, and the reason went with it
    return false;
  }
  toastUndo(ctx, words, { n: undo ? res.change.n : null });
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
  const now = h("input", { type: "checkbox", checked: true });
  const by = whoSelect();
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
    let res;
    try {
      res = await api.set(project, { op: "session.add", ...body });
    } catch (e) {
      busy = false;
      add(clear(out), refusalView(e));
      return;
    }
    typed.delete(project);
    m.close();
    toast("The notes are added.", "ok");
    ctx.refreshAll().catch(() => {});
    if (!now.checked) return;
    try { // the campaign file's change is drafted too when that file can be read
      const d = await api.sessions(project);
      const s = arr(d.sessions).find((x) => `session:${x.id}` === res.change.item);
      if (s) pressed(by.value(), () => notesAsk(ctx, s, d.campaign_file && !d.file_problem ? "both" : "films", d.sessions));
    } catch (e) {
      toast(`Nothing is being drafted. ${errorText(e)}`, "error");
    }
  };
  const m = modal({
    title: "Add session notes", wide: true,
    body: [
      field("Title", title, "Such as the date, or what the table called the night."),
      field("Notes", area, "They stay in this world's folder. What is typed here is kept until it is added."),
      h("div", { class: "ses-now" }, h("label", {}, now, h("span", {}, " Draft from them now", h("span", { class: "small muted" }, ": the films and scenes, then the change to the campaign file when that is set"))), h("span", {}, "by"), by.el), out],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("new", "Add the notes"), kind: "primary", onClick: () => submit() }],
  });
}
