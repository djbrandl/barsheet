// barsheet: panels shown on an item: the job's package (GET job) and the reports registered on an item (GET reviews).
// Facts only: what the package holds and what is missing from it; who wrote a report, when, and whether the file it
// reviewed has changed since.

import { api } from "./api.js";
import { h, add, clear, fmt, pill, gradePill, button, spinner, errorText, reader, mediaThumb, openFile } from "./ui.js";
import { opAction, runOp } from "./form.js";
import { modelCards, shortName, h3Works } from "./jobmodels.js";
import { promptCheck } from "./promptcheck.js";

const arr = (x) => (Array.isArray(x) ? x : []);

/** Refetch the project and update the open view (the shell's refreshAll), so the page shows the write. */
const refreshAll = (ctx) => (ctx.refreshAll ? ctx.refreshAll() : ctx.refreshProject());

// ----------------------------------------------------------------------------- the package
/**
 * The package panel of a job: target, grade, the job against each model, prompt version and text, references with
 * roles, length, problems, whether the written package is out of date, Write package. out: where the answer to aiming
 * the job at another model goes; it outlives this panel, which another target rebuilds. -> {el, reload()}.
 */
export function packagePanel(ctx, jid, out) {
  // the facts are repainted; the Write package action stays put, so its result and the keyboard focus survive a reread
  const body = h("div", {}, h("div", { class: "muted small" }, spinner(), " Reading the job..."));
  const write = opAction({
    project: ctx.project, label: "Write package", kind: "small primary", body: { op: "package.write", job: jid },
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
      host: out, says: () => [h("div", {}, `Aimed at ${shortName(m)}.`), m.uses ? h("div", { class: "small muted" }, h3Works(m)) : null],
    });
    aiming = false;
    out.scrollIntoView({ block: "nearest" });
    if (res) await refreshAll(ctx).catch(() => {});
    await reload(); // after a refusal too: what stood against it (a run that is going) is read again
  };

  function paint(d) {
    const sig = JSON.stringify(d);
    if (sig === lastSig) return;
    lastSig = sig;
    const job = d.job || {};
    const pkg = d.package || null;
    const problems = arr(d.problems);
    const written = d.written || {};
    const writtenText = !written.exists ? "not written yet"
      : written.stale === true ? "out of date: the job changed since it was written"
        : written.stale === false ? "up to date" : "written; could not be compared with the job";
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
        ["Target", (arr(d.models).find((m) => m.now) || {}).label || job.target || "not set"],
        // the model treats a job with no stored grade as final (it was made before drafts existed)
        ["Grade", h("span", {}, gradePill(job.grade),
          job.waiver ? h("span", { class: "small muted" }, ` made final as it stands, ${fmt.date(job.waiver.date)}`) : null)],
        ["Length", pkg && pkg.duration_s !== undefined && pkg.duration_s !== null ? `${pkg.duration_s} s` : job.duration_s ? `${job.duration_s} s` : "not set"],
        ["H3", job.h3 ? [d.h3_works ? `works ${d.h3_works}` : "", job.h3.width && job.h3.height ? `${job.h3.width}x${job.h3.height}` : "", job.h3.final ? "final quality" : "", job.h3.continuity && job.h3.continuity !== "none" ? `continuity ${job.h3.continuity}` : ""].filter(Boolean).join(" · ") : null],
        ["Written package", writtenText],
      ]),
      modelCards(d.models, modelOpen, (m) => aim(d.scene, m)),
      promptBox,
      h("div", { class: "fm-sub" }, `References (${arr(d.refs).length})`),
      arr(d.refs).length
        ? h("div", { class: "pk-refs" }, arr(d.refs).map((r) =>
            h("div", { class: "pk-ref" },
              r.url ? mediaThumb({ exists: true, url: r.url, kind: r.kind, name: r.path, path: r.path }, { onClick: () => openFile({ exists: true, url: r.url, kind: r.kind, name: r.path, path: r.path }, ctx.project) }) : h("div", { class: "thumb placeholder" }, r.kind || "file"),
              h("div", { class: "row wrap" }, h("span", { class: "mono small" }, r.id), pill("none", r.role), r.at_s !== null && r.at_s !== undefined ? h("span", { class: "small muted" }, `at ${r.at_s} s`) : null),
              r.about ? h("div", { class: "small muted" }, r.about) : null)))
        : h("p", { class: "small faint" }, "This job sends no library entries."),
      h("div", { class: "fm-sub" }, `Problems (${problems.length})`),
      problems.length ? h("ul", { class: "pk-problems" }, problems.map((p) => h("li", { class: "small" }, p))) : h("p", { class: "small muted" }, "No problem found."),
      arr(d.real_notices).map((x) => h("p", { class: "small amber" }, `Notice: ${x}`)),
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
/** The reports registered on an item: by, model, date, file changed since, not verified; the text read as text. */
export function reportsBlock(ctx, key, { title = "Reports" } = {}) {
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
    const sig = JSON.stringify(reports);
    if (sig === lastSig) return;
    lastSig = sig;
    clear(host);
    if (!reports.length) return;
    add(host,
      h("div", { class: "fm-sub" }, `${title} (${reports.length})`),
      h("ul", { class: "pk-replist" }, reports.map((r) =>
        h("li", { class: "row wrap" },
          h("span", { class: "small" }, `${r.by === "gemini" ? "Gemini" : r.by === "claude" ? "Claude" : r.by || "unknown"}'s report`),
          r.model ? h("span", { class: "small muted" }, r.model) : null,
          r.date ? h("span", { class: "small muted" }, fmt.datetime(r.date) || r.date) : null,
          r.stale ? pill("stale", "file changed since") : null,
          r.verified ? null : pill("none", "not verified as having read the file"),
          r.file && r.file.exists && r.file.text_url
            ? button("Read", { small: true, onClick: () => reader({ title: `${r.id}: ${r.path || ""}`, textUrl: r.file.text_url }) })
            : h("span", { class: "small faint" }, "the report file is not on disk")))));
  }
  reload();
  return { el: host, reload };
}
