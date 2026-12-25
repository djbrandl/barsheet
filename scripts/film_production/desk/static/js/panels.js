// barsheet: panels shown on an item: the job's package (GET job) and the reports registered on an item (GET reviews).
// Facts only: what the package holds and what is missing from it; who wrote a report, when, and whether the file it
// reviewed has changed since.

import { act } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, pill, gradePill, button, spinner, errorText, reader, mediaThumb, openFile } from "./ui.js";
import { opAction, runOp } from "./form.js";
import { modelCards, shortName, h3Works } from "./jobmodels.js";
import { answerWords, factRows, withFacts, withoutWords } from "./facts.js";
import { stepHref } from "./nav.js";
import { promptCheck } from "./promptcheck.js";
import { told, titleOf, inWords } from "./names.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** Refetch the project and update the open view (the shell's refreshAll), so the page shows the write. */
const refreshAll = (ctx) => (ctx.refreshAll ? ctx.refreshAll() : ctx.refreshProject());

// ----------------------------------------------------------------------------- the package
/**
 * The package panel of a job: target, grade, the job against each model, prompt version and text, references with
 * roles, length, problems, whether the written package is out of date, Write package. out: where the answer to aiming
 * the job at another model goes; it outlives this panel, which another target rebuilds. counted(n): how many problems it has,
 * after each read (the page folds the panel). -> {el, reload()}.
 */
export function packagePanel(ctx, jid, out, counted = () => {}) {
  // the facts are repainted; the Write package action stays put, so its result and the keyboard focus survive a reread
  const body = h("div", {}, h("div", { class: "muted small" }, spinner(), " Compiling the package..."));
  const write = opAction({
    project: ctx.project, label: act("export", "Write the package"), kind: "small primary", body: { op: "package.write", job: jid },
    onDone: async () => { await refreshAll(ctx).catch(() => {}); await reload(); },
  });
  write.el.hidden = true;
  const host = h("div", { class: "pk" }, body, write.el);
  const promptOpen = { v: false };
  const checkOpen = {};
  const modelOpen = {};
  let aiming = false;
  let seq = 0;
  let lastSig = "";

  const facts = (rows) => h("dl", { class: "kv" }, rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));

  const aim = async (scene, m) => {
    if (aiming) return;
    aiming = true;
    const res = await runOp(ctx.project, { op: "job.set", scene, id: jid, ...m.set }, {
      host: out, view: () => h("div", { class: "fm-result", attrs: { role: "status" } }, h("div", {}, `Aimed at ${shortName(m)}.`), m.uses ? h("div", { class: "small muted" }, h3Works(m)) : null),
    });
    aiming = false;
    out.scrollIntoView({ block: "nearest" });
    if (res) await refreshAll(ctx).catch(() => {});
    await reload();
  };

  function paint(d) {
    const sig = JSON.stringify(d);
    if (sig === lastSig) return;
    lastSig = sig;
    const job = d.job || {};
    const pkg = d.package || null;
    const problems = arr(d.problems);
    counted(problems.length + (d.package_error ? 1 : 0));
    const written = d.written || {};
    const writtenText = !written.exists ? "not written yet"
      : written.stale === true ? "written; out of date with the model"
        : written.stale === false ? "written; agrees with the model" : "written; could not be compared";
    const promptBox = d.prompt
      ? h("details", { class: "pk-prompt", open: promptOpen.v, on: { toggle: (e) => { promptOpen.v = e.currentTarget.open; } } },
          h("summary", { class: "small" }, `Prompt ${d.prompt.v}${d.prompt.text ? ` (${d.prompt.text.length} characters)` : ""}`),
          h("pre", { class: "pk-text" }, d.prompt.text || "(the file could not be read)"))
      : h("p", { class: "small faint" }, "No prompt version yet.");
    write.el.hidden = false;
    clear(body);
    add(body,
      d.package_error ? h("div", { class: "hint red" }, d.package_error) : null,
      facts([
        ["Model", (arr(d.models).find((m) => m.now) || {}).label || job.target || "not set"],
        ["Meant as", gradePill(job.grade)], // a job with no stored grade was made before drafts existed: final
        ["Length", pkg && pkg.duration_s !== undefined && pkg.duration_s !== null ? `${pkg.duration_s} s` : job.duration_s ? `${job.duration_s} s` : "not set"],
        ["H3", job.h3 ? [job.h3.mode, job.h3.width && job.h3.height ? `${job.h3.width}x${job.h3.height}` : "", job.h3.final ? "final" : "", job.h3.continuity ? `continuity ${job.h3.continuity}` : ""].filter(Boolean).join(" · ") : null],
        ["What it would send", writtenText],
      ]),
      modelCards(d.models, modelOpen, (m) => aim(d.scene, m)),
      promptBox,
      h("div", { class: "fm-sub" }, `References (${arr(d.refs).length})`),
      arr(d.refs).length
        ? h("div", { class: "pk-refs" }, arr(d.refs).map((r) =>
            h("div", { class: "pk-ref" },
              r.url ? mediaThumb({ exists: true, url: r.url, kind: r.kind, name: r.path, path: r.path }, { onClick: () => openFile({ exists: true, url: r.url, kind: r.kind, name: r.path, path: r.path }, ctx.project) }) : h("div", { class: "thumb placeholder" }, r.kind || "file"),
              h("div", { class: "row wrap" }, h("span", { class: "small", title: r.id }, titleOf(`library:${r.id}`)), pill("none", r.role), r.at_s !== null && r.at_s !== undefined ? h("span", { class: "small muted" }, `at ${r.at_s} s`) : null),
              r.about ? h("div", { class: "small muted" }, r.about) : null)))
        : h("p", { class: "small faint" }, "This run sends no pictures or sounds."),
      h("div", { class: "fm-sub" }, `Problems (${problems.length})`),
      problems.length ? h("ul", { class: "pk-problems" }, problems.map((p) => h("li", { class: "small" }, told(p)))) : h("p", { class: "small muted" }, "Nothing stands in its way."),
      promptCheck(d.prompt_check, checkOpen));
  }

  async function reload() {
    const mine = ++seq;
    try {
      const d = await api.job(ctx.project, jid);
      if (mine === seq) paint(d);
    } catch (e) {
      if (mine === seq) {
        lastSig = "";
        clear(body).appendChild(h("div", { class: "hint red" }, errorText(e)));
      }
    }
  }

  reload();
  return { el: host, reload };
}

// ----------------------------------------------------------------------------- reports
/**
 * The reports registered on an item: by, model, date, file changed since, not verified; the text read as text. The newest
 * one that lists facts shows them, and any with a flag still open (seek: their times go to that place in the player), then the open ones that reviews of
 * other items filed here (a shot's, from its takes). none: what is said when there is no report.
 */
export function reportsBlock(ctx, key, { title = "Reports", seek = null, none = "" } = {}) {
  const host = h("div", { class: "pk-reports" });
  let seq = 0;
  let lastSig = "";
  async function reload() {
    const mine = ++seq;
    let d;
    try {
      d = await api.reviews(ctx.project, key);
    } catch (e) {
      if (mine === seq) clear(host).appendChild(h("div", { class: "small faint" }, errorText(e)));
      return;
    }
    if (mine !== seq) return;
    const reports = arr(d.reports);
    const here = arr(d.flags).filter((f) => f.state === "open" || f.state === "task");
    const shown = withFacts(reports);
    const sig = JSON.stringify([reports, here]);
    if (sig === lastSig) return;
    lastSig = sig;
    clear(host);
    if (here.length) {
      add(host,
        h("div", { class: "fm-sub" }, `What Gemini lists in reviews of its takes, guides and cut (${here.length})`),
        factRows(here, { lead: (f) => {
          const m = /^take:([^/]+)\/(\d+)$/.exec(f.of || "");
          if (/^film:/.test(f.of || "")) return h("a", { class: "small", href: stepHref(ctx.project, f.of.slice(5), "cut") }, "the whole cut");
          return m ? h("a", { class: "small", href: `${stepHref(ctx.project, ctx.film, "shoot", m[1])}/${m[2]}` }, inWords(f.of)) : h("span", { class: "small muted" }, inWords(String(f.of || "")));
        } }));
    }
    if (!reports.length) {
      if (none) add(host, h("p", { class: "small muted" }, none));
      return;
    }
    add(host,
      h("div", { class: "fm-sub" }, `${title} (${reports.length})`),
      h("ul", { class: "pk-replist" }, reports.map((r) =>
        h("li", { class: "row wrap" },
          h("span", { class: "small" }, `${r.by === "gemini" ? "Gemini" : r.by === "claude" ? "Claude" : r.by || "unknown"}'s report`),
          r.model ? h("span", { class: "small muted" }, r.model) : null,
          r.date ? h("span", { class: "small muted" }, fmt.datetime(r.date) || r.date) : null,
          r.arrival ? h("span", { class: "small muted" }, "sent by the film's review on arrival") : null,
          r.stale ? pill("stale", "file changed since") : null,
          r.verified ? null : pill("none", "not verified as having read the file"),
          withoutWords(r.unread) ? h("span", { class: "small warn", title: "The reviewer did not confirm opening it" }, withoutWords(r.unread)) : null,
          r.file && r.file.exists && r.file.text_url
            ? button(act("open", "Read"), { small: true, onClick: () => reader({ title: "Gemini's report", textUrl: r.file.text_url }) })
            : h("span", { class: "small faint" }, "the report file is not on disk"),
          answerWords(r) ? h("span", { class: "small muted" }, answerWords(r)) : null,
          shown.includes(r) && arr(r.flags).length ? factRows(r.flags, { seek }) : null))));
  }
  reload();
  return { el: host, reload };
}
