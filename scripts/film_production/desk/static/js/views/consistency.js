// barsheet: "Contradictions", a section of the world page (#/p/<world>/contradictions). One press has an assistant read every script,
// the cast list, the places, the locks and the backgrounds in one pass; each contradiction is a row with both places it stands in. The
// read is a turn of the world's conversation, which shows it running; the list here is the last finished one.
// "Check the Film" on a film's page is the same of its scenes and prompts, with what the desk tells by itself above it, whether it is done
// by itself after a change asked for in the conversation, and a press that has an assistant fix what is named.

import { act, byAi } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, spinner, errorText, toast } from "../ui.js";
import { ai, checks, whyNot, whoOf, costWords, destination } from "../models.js";

const POLL_MS = 1500;
const AUTO_CHECK = "film-desk.film-check"; // as in claude.js: "0" is off
const ROUTINE = "change-through-the-film";
const ASK_MAX = 15000; // characters of a message that names what to fix; a longer one is refused
const SAYS = { // the words of the two
  world: { press: "Check for Contradictions", reads: "every script, the cast list, the places, the locks and the backgrounds in one pass, words only", none: "No film of this world has a script that can be read yet.",
    flag: "on the cast member or place it names, else on the world", clean: "named no contradiction" },
  film: { press: "Check the Film", reads: "every scene, shot and prompt of this film, a few scenes at a time with the whole film in short beside them, words only: the characters, their condition, the staging, the action and the look", none: "No take of this film has a prompt that can be read yet.",
    flag: "on the first thing it names", clean: "named nothing that does not agree" },
};
const ENDED = { stopped: "was stopped", timeout: "ran out of time", error: "ended with an error" };
const many = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** What is said of a quote that is not simply there, once. */
function foundText(p) {
  if (p.found === null) return " Too few words to look for there.";
  if (p.found === 0) return " These words were not found there as quoted.";
  return p.found > 1 ? ` These words stand there ${p.found} times${p.line ? "; the first is named" : ""}.` : "";
}

/** One place: its link, its line, the words there. */
function placeRow(p) {
  return h("li", {},
    h("a", { href: p.link }, p.label),
    h("span", { class: "muted" }, p.line ? `, line ${p.line}` : ""),
    ": ", h("q", {}, p.quote),
    h("span", { class: p.found > 1 ? "muted" : "warn" }, foundText(p)),
    p.changed ? h("span", { class: "warn" }, " Changed since this was read.") : null);
}

const auto = () => { try { return localStorage.getItem(AUTO_CHECK) !== "0"; } catch { return true; } };
const setAuto = (on) => { try { localStorage.setItem(AUTO_CHECK, on ? "1" : "0"); } catch { /* no storage: it stays on */ } };

/** What an assistant is asked when it is to fix what a check of film `film` names. */
function fixText(world, film, last, gaps) {
  const rows = last ? last.rows.map((r) => `${r.pass ? `${r.pass}: ` : ""}${r.what} (${r.a.label} [${r.a.item}]; ${r.b.label} [${r.b.item}])`) : [];
  const out = [`Fix what the check of film ${film} names, by the routine ${ROUTINE} (pipelines/film/routines/${ROUTINE}.md).`];
  if (gaps.length) out.push(`Left out of a prompt or clashing between scenes: ${gaps.length}, listed by fp film-check ${world} --film ${film} --gaps.`);
  let n = 0;
  for (; n < rows.length && out.join("\n").length + rows[n].length < ASK_MAX; n++) out.push(`${n + 1}. ${rows[n]}`);
  if (n < rows.length) out.push(`${rows.length - n} more are not listed here: say so in the report.`);
  return out.join("\n");
}

/** The section's body, kept while the page redraws around it; with a film its check. -> {el, fact, reload, stop} */
export function consistencyBody(ctx, film = null) {
  const says = SAYS[film ? "film" : "world"];
  const el = h("div", {});
  const fact = h("span", {}); // how many, for the section's fold
  const project = ctx().project;
  const problem = h("p", { class: "small red", attrs: { role: "alert" } });
  let timer = 0;
  let seq = 0;
  let gone = false;
  let open = false; // "What is sent to Google", kept through the redraws while a read runs

  async function flagRow(last, row, press) {
    problem.textContent = "";
    press.disabled = true;
    try {
      await api.set(project, { op: "check.flag", at: row.at || last.at, n: row.n, ...(film ? { film } : {}) });
      toast("Flagged.", "ok");
      await ctx().refreshAll().catch(() => {});
    } catch (e) {
      problem.textContent = `It was not flagged: ${errorText(e)}`;
      press.disabled = false;
    }
  }

  function lastRead(last) {
    return [
      film ? h("p", { class: "small muted wd-note" }, `Last reading ${fmt.datetime(last.at)}. Read as they are now: ${last.read.join("; ") || "no scene"}.${last.changed ? " Who or what is in the film, or its look, was changed since." : ""}`)
        : h("p", { class: "small muted wd-note" }, `Read ${fmt.datetime(last.at)}: ${last.read.join("; ")}.${last.changed ? " Something was changed, added or removed since." : ""}`),
      film && last.open.length ? h("p", { class: "small warn" }, `Not read yet, or changed since: ${last.open.join("; ")}.`) : null,
      last.missing.length ? h("p", { class: "small muted wd-note" }, `Not read: ${last.missing.join("; ")}.`) : null,
      last.rows.length ? null : h("p", {}, `${last.by} ${says.clean}.`),
      last.rows.map((r) => {
        const press = button(act("remind"), { small: true, title: `Files it as an open flag, by ${last.by}, ${says.flag}`, onClick: () => flagRow(last, r, press) });
        return h("div", { class: "fl-row" },
          h("div", { class: "fl-row-text" }, h("span", {}, r.pass ? h("b", {}, `${r.pass}: `) : null, r.what), h("ul", { class: "wd-places small" }, placeRow(r.a), placeRow(r.b))),
          h("div", { class: "fl-row-acts" }, r.flag ? h("span", { class: "small muted" }, `Flag ${r.flag.id}, ${r.flag.state}`) : press));
      }),
      last.left_out ? h("p", { class: "small muted wd-note" }, `${many(last.left_out, "row")} of the answer left out: no two places named.`) : null,
      last.over ? h("p", { class: "small muted wd-note" }, `${many(last.over, "more row")} not shown: a read keeps ${last.keeps}.`) : null,
    ];
  }

  function draw(d) {
    const reader = d.reader || checks(); // another than the usual one where that would not get all of it
    const to = destination(reader);
    const why = whyNot(reader) ? whyNot(reader) : !d.ready ? says.none : "";
    const readBy = (words, parts, title) => button(byAi(act("check_gemini", `${words}${to ? ` (Sends to ${to})` : ""}`), { reads: true }), { small: true, title, disabled: !!why || d.running, onClick: () => {
      const said = ctx().checkWorld((refused) => { // it has ended: a refusal has no line in the conversation's file
        if (gone) return;
        if (refused) problem.textContent = refused;
        reload();
      }, film, reader, parts);
      problem.textContent = said === "started" ? "" : said;
      if (said === "started") draw({ ...d, running: true });
    } });
    const parts = d.parts || { all: [], changed: [] };
    const press = readBy(says.press, parts.all);
    const rest = film && parts.changed.flat().length < parts.all.flat().length && parts.changed.length ? readBy("Check What Changed", parts.changed, "The scenes changed or not read since their last reading, with the one before and after each") : null;
    const gaps = d.gaps || [];
    const named = gaps.length + (d.last ? d.last.rows.length : 0);
    fact.textContent = film ? [d.last ? "" : "not read yet", named ? `${named} named` : ""].filter(Boolean).join(", ") || "nothing named" : d.last ? many(d.last.rows.length, "row") : "not read yet";
    const by = film ? h("input", { type: "checkbox", checked: auto() }) : null;
    if (by) by.addEventListener("change", () => setAuto(by.checked));
    clear(el);
    add(el,
      h("p", { class: "small muted wd-note" }, `${whoOf(reader)} reads ${says.reads}. ${film ? `${many(parts.all.length, "reading")} for the whole film, one after the other. Time of one` : "Time"}: ${d.time}. ${costWords(reader)}`),
      h("div", { class: "row wrap" }, press, rest,
        film && named ? button(act("write_ai", `Have ${ai()} Fix These`), { small: true, disabled: d.running, title: "What stands against its scene is written anew from the scene; what is yours to decide is asked. No video is made.",
          onClick: () => ctx().askClaude(fixText(project, film, d.last, gaps), { send: true }) }) : null,
        d.running ? h("span", { class: "small muted" }, spinner(), " Reading. The conversation shows it, with Stop.") : d.more ? h("span", { class: "small muted" }, "The next reading follows when the conversation is free.") : why ? h("span", { class: "small muted" }, why) : null),
      by ? h("label", { class: "small", title: "After an answer in the conversation that wrote a new prompt of this film" }, by, " Check by itself after a change asked for in the conversation") : null,
      problem,
      d.sends.length || d.cut.length ? h("details", { class: "small wd-note", open, on: { toggle: (e) => { if (e.target.isConnected) open = e.target.open; } } },
        h("summary", {}, `What is sent${to ? ` to ${to}` : ""} (${d.sends.length}${d.cut.length ? `, and ${d.cut.length} not or not whole` : ""})`),
        h("ul", { class: "wd-places" }, d.sends.map((s) => h("li", {}, s)), d.cut.map((s) => h("li", { class: "warn" }, s)),
          d.missing.map((s) => h("li", { class: "warn" }, `not sent: ${s}`)))) : null,
      !d.running && ENDED[d.ended] ? h("p", { class: "small warn" }, `The newest read ${ENDED[d.ended]}${d.last ? "; this is the one before it." : "."}`) : null,
      gaps.length ? [h("h3", {}, "Left out, or not as in the scene before"), h("ul", { class: "wd-places small" }, gaps.map((g) => h("li", {}, h("a", { href: g.link }, g.label), `: ${g.says}`)))] : null,
      d.last ? [film ? h("h3", {}, "Do not agree") : null, lastRead(d.last)] : null);
    clearTimeout(timer);
    if (d.running || d.more) timer = setTimeout(reload, POLL_MS);
  }

  async function reload() {
    if (gone) return;
    const mine = ++seq;
    let d;
    try {
      d = await api.consistency(project, film);
    } catch (e) {
      if (gone || mine !== seq) return;
      clearTimeout(timer);
      clear(el).appendChild(h("p", { class: "small faint" }, `The last read could not be shown: ${errorText(e)}`));
      return;
    }
    if (!gone && mine === seq) draw({ ...d, more: !!film && ctx().checkGoesOn(film) });
  }

  reload();
  return { el, fact, reload, stop: () => { gone = true; clearTimeout(timer); } };
}
