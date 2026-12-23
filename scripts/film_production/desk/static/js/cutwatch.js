// barsheet: the whole cut watched by Gemini (E39), a section of the Cut page. "Watch the whole cut" opens the run panel for
// the film (review_run.py joins the approved takes and the laid sound for it and deletes the file after). Under it, each
// shot's time in the plan against the time it was seen, and what the review lists. Every time is on the film's clock.

import { api } from "./api.js";
import { h, add, clear, fmt, button, section, errorText } from "./ui.js";
import { reportsBlock } from "./panels.js";
import { openRun } from "./runs.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const SAME_S = 0.1; // a difference under this reads as none
const span = (x) => (Array.isArray(x) && x.length === 2 ? `${fmt.tc(x[0])} to ${fmt.tc(x[1])}` : "");
const secs = (x) => `${Math.round(Math.abs(x) * 10) / 10} s`;

/** "starts 0.4 s late, runs 0.2 s short", "as planned", or what stands in the way of saying. */
export function offWords(s) {
  if (!s.plan) return "no time in the plan";
  if (!arr(s.takes).length) return "no approved take";
  if (s.watched === "not seen") return "not found in the cut";
  if (s.watched !== "seen") return "";
  if (typeof s.starts_s !== "number") return "the plan's time changed since";
  const out = [];
  if (Math.abs(s.starts_s) >= SAME_S) out.push(`starts ${secs(s.starts_s)} ${s.starts_s > 0 ? "late" : "early"}`);
  if (Math.abs(s.runs_s) >= SAME_S) out.push(`runs ${secs(s.runs_s)} ${s.runs_s > 0 ? "long" : "short"}`);
  return out.join(", ") || "as planned";
}

/** The section: {el, reload}. goTo(scene id, seconds in the scene) moves the page's player there. */
export function cutWatch(ctx, film, goTo) {
  const host = h("div", {});
  let data = null;
  let seq = 0;
  let sig = "";
  const go = (t) => {
    const sc = arr(data && data.scenes).findLast((s) => t >= s.at_s && s.length_s > 0);
    if (sc) goTo(sc.id, Math.min(t - sc.at_s, sc.length_s));
  };
  const reports = reportsBlock(ctx, `film:${film}`, { title: "Reports on the whole cut", seek: go });
  const watch = button("Watch the whole cut", {
    small: true, title: "Opens the list of what would go to Google; nothing is sent before your press",
    onClick: () => openRun(ctx, { kind: "review", item: `film:${film}`, title: "Watch the whole cut with Gemini" }),
  });

  const row = (s) => {
    const off = offWords(s);
    const at = (x) => (x ? button(span(x), { small: true, title: "Go to this time", onClick: () => go(x[0]) }) : null);
    return h("tr", {},
      h("th", { class: "mono", attrs: { scope: "row" } }, s.id),
      h("td", {}, s.plan ? at(s.plan) : h("span", { class: "faint" }, "none")),
      h("td", {}, arr(s.takes).map((t) => `take ${t.n} of ${t.job}`).join(", ") || h("span", { class: "faint" }, "none")),
      h("td", {}, at(s.seen) || h("span", { class: "faint" }, s.watched === "not seen" ? "not seen" : "no time read")),
      h("td", { class: off === "as planned" ? "muted" : "" }, off));
  };

  function paint() {
    const r = data.report;
    const shots = arr(data.shots);
    add(clear(host),
      !data.takes ? h("p", { class: "muted" }, "No approved take is on this film's cut yet, so there is nothing to watch. Approve takes at Pick first.") : null,
      r ? h("p", { class: `small ${r.changed || !r.verified ? "amber" : "muted"}` }, [
        `Seen: Gemini's times, ${fmt.datetime(r.date) || r.date}.`,
        r.changed ? " The cut or its plan changed since, so these times are of an earlier cut." : "",
        r.verified ? "" : " That report is not verified as having read the file, so its times are left out."].join("")) : null,
      shots.length ? h("table", { class: "wd-spend tl-times" },
        h("thead", {}, h("tr", {}, ["Shot", "Planned", "In the cut", "Seen", "Against the plan"].map((c) => h("th", { attrs: { scope: "col" } }, c)))),
        h("tbody", {}, shots.map(row))) : null,
      arr(data.left_out).length ? [h("div", { class: "small amber" }, "Left out of the cut:"), h("ul", { class: "small" }, data.left_out.map((x) => h("li", {}, x)))] : null);
    watch.disabled = !data.takes;
  }

  async function reload() {
    const mine = ++seq;
    let d;
    try {
      d = await api.cutTimes(ctx.project, film);
    } catch (e) {
      if (mine === seq) { sig = ""; add(clear(host), h("div", { class: "small red" }, errorText(e))); }
      return;
    }
    if (mine !== seq) return;
    data = d;
    const now = JSON.stringify(d);
    if (now !== sig) { sig = now; paint(); }
    reports.reload();
  }

  const el = section("The whole cut, watched", { actions: [watch] },
    h("p", { class: "small muted" }, "Gemini watches the film's approved takes in order, with their sound and the sounds laid under them, and says when each shot is on screen. The file is made for the review and deleted after it. Every time is on the film's own clock."),
    host, reports.el);
  reload();
  return { el, reload };
}
