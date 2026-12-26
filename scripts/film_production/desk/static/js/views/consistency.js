// barsheet: "Contradictions", a section of the world page (#/p/<world>/contradictions). One press has an assistant read every script,
// the cast list, the places, the locks and the backgrounds in one pass; each contradiction is a row with both places it stands in. The
// read is a turn of the world's conversation, which shows it running; the list here is the last finished one.

import { act, byAi } from "../icons.js";
import { api } from "../api.js";
import { h, add, clear, fmt, button, spinner, errorText, toast } from "../ui.js";
import { UNPROVEN, GEMINI, checks, whyNot, whoOf, assistantOf, costWords, destination } from "../models.js";

const POLL_MS = 1500;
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

/** The section's body, kept while the page redraws around it. -> {el, reload, stop} */
export function consistencyBody(ctx) {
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
      await api.set(project, { op: "check.flag", at: last.at, n: row.n });
      toast("Flagged.", "ok");
      await ctx().refreshAll().catch(() => {});
    } catch (e) {
      problem.textContent = `It was not flagged: ${errorText(e)}`;
      press.disabled = false;
    }
  }

  function lastRead(last) {
    return [
      h("p", { class: "small muted wd-note" }, `Read ${fmt.datetime(last.at)}: ${last.read.join("; ")}.${last.changed ? " Something was changed, added or removed since." : ""}`),
      last.missing.length ? h("p", { class: "small muted wd-note" }, `Not read: ${last.missing.join("; ")}.`) : null,
      last.rows.length ? null : h("p", {}, `${last.by} named no contradiction.`),
      last.rows.map((r) => {
        const press = button(act("remind"), { small: true, title: `Files it as an open flag, by ${last.by}, on the cast member or place it names, else on the world`, onClick: () => flagRow(last, r, press) });
        return h("div", { class: "fl-row" },
          h("div", { class: "fl-row-text" }, h("span", {}, r.what), h("ul", { class: "wd-places small" }, placeRow(r.a), placeRow(r.b))),
          h("div", { class: "fl-row-acts" }, r.flag ? h("span", { class: "small muted" }, `Flag ${r.flag.id}, ${r.flag.state}`) : press));
      }),
      last.left_out ? h("p", { class: "small muted wd-note" }, `${many(last.left_out, "row")} of the answer left out: no two places named.`) : null,
      last.over ? h("p", { class: "small muted wd-note" }, `${many(last.over, "more row")} not shown: a read keeps ${last.rows.length}.`) : null,
    ];
  }

  function draw(d) {
    const gemini = (ctx().health && ctx().health.gemini) || {};
    const reader = checks();
    const to = destination(reader);
    const why = whyNot(reader) ? whyNot(reader) : !d.ready ? "No film of this world has a script that can be read yet." : "";
    const press = button(byAi(act("check_gemini", `Check for contradictions${to ? ` (sends to ${to})` : ""}`), { reads: true }), { small: true, disabled: !!why || d.running, onClick: () => {
      const said = ctx().checkWorld((refused) => { // it has ended: a refusal has no line in the conversation's file
        if (gone) return;
        if (refused) problem.textContent = refused;
        reload();
      });
      problem.textContent = said === "started" ? "" : said;
      if (said === "started") draw({ ...d, running: true });
    } });
    fact.textContent = d.last ? many(d.last.rows.length, "row") : "not read yet";
    clear(el);
    add(el,
      h("p", { class: "small muted wd-note" }, `${whoOf(reader)} reads every script, the cast list, the places, the locks and the backgrounds in one pass, words only. Time: ${d.time}. ${costWords(reader)}`),
      assistantOf(reader).id === GEMINI && !gemini.proven ? h("p", { class: "small warn wd-note" }, UNPROVEN) : null,
      h("div", { class: "row wrap" }, press,
        d.running ? h("span", { class: "small muted" }, spinner(), " Reading. The conversation shows it, with Stop.") : why ? h("span", { class: "small muted" }, why) : null),
      problem,
      d.sends.length || d.cut.length ? h("details", { class: "small wd-note", open, on: { toggle: (e) => { if (e.target.isConnected) open = e.target.open; } } },
        h("summary", {}, `What is sent${to ? ` to ${to}` : ""} (${d.sends.length}${d.cut.length ? `, and ${d.cut.length} not or not whole` : ""})`),
        h("ul", { class: "wd-places" }, d.sends.map((s) => h("li", {}, s)), d.cut.map((s) => h("li", { class: "warn" }, s)),
          d.missing.map((s) => h("li", { class: "warn" }, `not sent: ${s}`)))) : null,
      !d.running && ENDED[d.ended] ? h("p", { class: "small warn" }, `The newest read ${ENDED[d.ended]}${d.last ? "; this is the one before it." : "."}`) : null,
      d.last ? lastRead(d.last) : null);
    clearTimeout(timer);
    if (d.running) timer = setTimeout(reload, POLL_MS);
  }

  async function reload() {
    if (gone) return;
    const mine = ++seq;
    let d;
    try {
      d = await api.consistency(project);
    } catch (e) {
      if (gone || mine !== seq) return;
      clearTimeout(timer);
      clear(el).appendChild(h("p", { class: "small faint" }, `The last read could not be shown: ${errorText(e)}`));
      return;
    }
    if (!gone && mine === seq) draw(d);
  }

  reload();
  return { el, fact, reload, stop: () => { gone = true; clearTimeout(timer); } };
}
