// A world as one archive, and what was kept before each removal: the Backup section of the world page, and the dialog
// that opens an archive as a new world (from there and from the list of worlds).

import { act, sign } from "./icons.js";
import { stayer } from "./nav.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, field, modal, spinner, emptyState, errorText, toast } from "./ui.js";
import { refusalView } from "./form.js";
import { openUndo } from "./activity.js";
import { writerOf } from "./models.js";

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;
const SHOWN = 5; // removals listed before "Show all"
const saving = new Set(); // worlds whose archive this page asked for and has no answer on yet
const said = new Map(); // world -> why its last archive was refused
const arr = (x) => (Array.isArray(x) ? x : []);
const files = (n) => `${n} ${n === 1 ? "file" : "files"}`;

/** The body of a world's Backup section: {el, reload}. It reads the folder itself, so a large world does not hold up its
    page. ctx() is the page's current context. */
export function backupBody(ctx) {
  const project = ctx().project;
  const el = h("div", {}, h("div", { class: "muted small" }, spinner(), " Reading the backups..."));
  const fact = h("span", {}); // how much, for the section's fold
  let all = false;
  let seq = 0;
  let now = null; // what an archive would hold: the server walks the whole folder for it, so it is asked once, and again after a save

  async function reload() {
    const n = ++seq;
    let d;
    try {
      d = await api.backups(project, !now);
    } catch (e) {
      if (n === seq) add(clear(el), h("div", { class: "hint red", attrs: { role: "alert" } }, errorText(e)));
      return;
    }
    now = d.now || now;
    if (n !== seq) return;
    paint(d);
    // saved from another window, or this page was left and opened again: look until it has ended
    if (d.saving && !saving.has(project)) setTimeout(() => { if (el.isConnected && n === seq) reload(); }, 5000);
  }

  function paint(d) {
    const busy = saving.has(project) || d.saving;
    const removed = arr(d.removed);
    fact.textContent = d.bytes ? fmt.bytes(d.bytes) : "nothing kept";
    add(clear(el),
      h("p", { class: "small muted wd-note" }, `One file with this world's folder in it${now ? `: ${files(now.files)}, ${fmt.bytes(now.bytes)} when this page was opened` : ""}. It is kept in the platform's folder, under ${d.folder}, which holds ${d.bytes ? fmt.bytes(d.bytes) : "nothing"} now. For a second disk, copy it from there. An archive holds everything in the world, its session notes too: keep it as private as they are.`),
      h("div", { class: "row wrap" },
        button(act("save_archive"), { kind: "small primary", disabled: busy, title: busy ? "The archive is being saved." : "", onClick: () => run(d) }),
        busy ? h("span", { class: "small muted" }, spinner(), " Saving the archive. You can go on working; a take or a conversation in this world waits.") : null),
      busy || !now ? null : h("p", { class: "small muted wd-note" }, `Time to save one: ${now.time}.`),
      h("div", { class: "fm-out", attrs: { role: "status" } }, busy ? null : said.get(project)),
      arr(d.archives).map((a) => archiveRow(ctx, a)),
      h("h3", { class: "wd-sub" }, "Kept before a removal"),
      h("p", { class: "small muted wd-note" }, `${removed.length
        ? "Before anything is removed, the ledger as it was is copied here, and any file the removal deletes."
        : "Nothing that was removed is kept here."} ${keptWords(d.days)}`),
      d.edits && d.edits.count ? h("p", { class: "small muted wd-note" }, `Also kept: the words before ${d.edits.count} ${d.edits.count === 1 ? "edit" : "edits"} in place, ${fmt.bytes(d.edits.bytes)}. Undo in the text's Activity puts them back.`) : null,
      (all ? removed : removed.slice(0, SHOWN)).map((r) => removedRow(ctx, r)),
      removed.length > SHOWN && !all ? button(sign("all", `Show All ${removed.length}`), { small: true, onClick: () => { all = true; paint(d); } }) : null);
  }

  async function run(d) {
    saving.add(project);
    said.delete(project);
    paint(d);
    try {
      await api.archive(project);
      now = null; // its time to save, and the folder it measured, are asked again
      toast("The archive is saved.", "ok");
    } catch (e) {
      said.set(project, refusalView(e));
    } finally {
      saving.delete(project);
    }
    await reload();
  }

  reload();
  return { el, fact, reload };
}

/** What stayed out of an archive or a kept folder, each with why. */
function leftOut(list) {
  const rows = arr(list);
  if (!rows.length) return null;
  const line = (x) => h("div", { class: "small warn" }, `Not in it: ${x.path} (${x.why})`);
  return h("div", {}, rows.slice(0, SHOWN).map(line),
    rows.length > SHOWN ? h("details", { class: "small" }, h("summary", {}, `${rows.length - SHOWN} more`), rows.slice(SHOWN).map(line)) : null);
}

function archiveRow(ctx, a) {
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      h("b", {}, a.error ? a.file : `Saved ${fmt.datetime(a.saved)}`),
      h("span", { class: "small muted" }, a.error || `${files(a.files)}, ${fmt.bytes(a.bytes)} · ${a.file.split("/").pop()}`),
      leftOut(a.left_out)),
    a.error ? null : h("div", { class: "fl-row-acts" }, button(act("copy", "Open as a New World"), { small: true, onClick: () => openArchive(ctx(), a) })));
}

/** How long what was removed is kept, in words; `days` 0 is for good, null could not be read. */
function keptWords(days) {
  const time = days ? `Each copy goes for good ${days} ${days === 1 ? "day" : "days"} after the removal, with the first change of the world from then on, and Activity says so`
    : days === 0 ? "The copies are kept for good" : "The set time cannot be read, so nothing is emptied";
  return `${time}; the time is the field Keep removed for, on this page. Archives are never emptied.`;
}

/** When a copy goes; one past its time goes with the world's next change, so it can still be put back. */
const goesWords = (at) => (!at ? "" : new Date(at) > new Date() ? `goes for good ${fmt.datetime(at)}` : "goes for good with the next change of this world");

function removedRow(ctx, r) {
  const kept = arr(r.files).filter((f) => f.kept);
  const stay = arr(r.files).filter((f) => f.stays);
  const gone = arr(r.files).filter((f) => !f.kept && !f.stays);
  return h("div", { class: "fl-row" },
    h("div", { class: "fl-row-text" },
      r.said.map((x) => h("span", {}, x)),
      h("span", { class: "small muted" }, [writerOf(r.by), r.at ? fmt.datetime(r.at) : "", kept.length ? `${files(kept.length)} and the ledger, ${fmt.bytes(r.bytes)}` : `the ledger, ${fmt.bytes(r.bytes)}`, goesWords(r.goes)].filter(Boolean).join(" · ")),
      stay.length ? h("span", { class: "small muted" }, `Still in the world's folder: ${stay.map((f) => f.path).join(", ")}`) : null,
      kept.map((f) => leftOut(f.left_out)),
      gone.map((f) => h("span", { class: "small warn" }, `Not kept: ${f.path} (${f.why})`))),
    h("div", { class: "fl-row-acts" }, button(act("put_back"), { small: true, disabled: r.undone || r.change === null,
      title: r.undone ? "It was put back already." : r.change === null ? "It cannot be put back from here: its change is not in the history." : "See what goes back first", onClick: () => openUndo(ctx(), { n: r.change, item: "project", label: r.said[0] }) })));
}

/** Open an archive as a new world: `chosen` one, or one picked from every archive there is. */
export async function openArchive(ctx, chosen = null) {
  let list = chosen ? [chosen] : [];
  let folder = "";
  if (!chosen) {
    try {
      const d = await api.allBackups();
      list = arr(d.archives);
      folder = d.folder;
    } catch (e) {
      return void toast(errorText(e), "error");
    }
  }
  const good = list.filter((a) => !a.error);
  const where = folder ? h("p", { class: "small muted" }, `An archive from another disk or PC: put its file in the folder ${folder}, in the platform's folder, then open this again.`) : null;
  const broken = list.filter((a) => a.error).map((a) => h("p", { class: "small warn" }, `${a.file}: ${a.error}`));
  if (!good.length) {
    modal({ title: "Open an archive", body: [emptyState("There is no archive yet. A world's page saves one, under Backup."), broken, where] });
    return;
  }
  const taken = new Set(arr(ctx.projects && ctx.projects.projects).concat(arr(ctx.projects && ctx.projects.others)).map((p) => p.name.toLowerCase()));
  const free = (world) => {
    if (!taken.has(world.toLowerCase())) return world;
    let n = 2;
    while (taken.has(`${world}_${n}`.toLowerCase())) n += 1;
    return `${world}_${n}`;
  };
  const pick = h("select", { class: "select" }, good.map((a, i) => h("option", { value: String(i) }, `${a.title || a.world}, saved ${fmt.datetime(a.saved)}, ${fmt.bytes(a.bytes)}`)));
  const name = h("input", { class: "input", type: "text", autocomplete: "off", attrs: { spellcheck: "false" }, value: free(good[0].world) });
  const time = (a) => h("p", { class: "small muted" }, `Time to open it: ${a.time}.`);
  const missing = h("div", {}, time(good[0]), leftOut(good[0].left_out));
  pick.addEventListener("change", () => {
    const a = good[Number(pick.value)];
    name.value = free(a.world);
    add(clear(missing), time(a), leftOut(a.left_out));
  });
  const out = h("div", {});
  let busy = false;
  const submit = async () => {
    if (busy) return;
    const nm = name.value.trim();
    if (!NAME_RE.test(nm)) {
      add(clear(out), h("div", { class: "hint red", attrs: { role: "alert" } }, "The folder name needs letters or digits to start, then only letters, digits, dot, dash and underscore."));
      return void name.focus();
    }
    busy = true;
    const stayed = stayer();
    add(clear(out), h("div", { class: "small muted" }, spinner(), " Opening..."));
    try {
      await api.openBackup({ file: good[Number(pick.value)].file, name: nm });
    } catch (e) {
      busy = false;
      add(clear(out), refusalView(e));
      return;
    }
    m.close();
    toast(`Opened as ${nm}.`, "ok");
    await ctx.refreshProjects().catch(() => {});
    if (stayed()) ctx.navigate(`#/p/${encodeURIComponent(nm)}`);
  };
  const m = modal({
    title: "Open an archive",
    body: [
      h("p", { class: "small muted" }, "It opens as a new world, as it was when it was saved. No world that is there changes. Its conversations keep their text and start a new session. A paid take that was sent and not fetched stays with the world that sent it; if that world is gone, give this one its name."),
      chosen ? null : field("Archive", pick),
      missing,
      field("Folder name of the new world", name, "The title stays the saved one; change it on the world's page."),
      out, broken, where,
    ],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("open", "Open It"), kind: "primary", onClick: () => submit() }],
  });
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
}
