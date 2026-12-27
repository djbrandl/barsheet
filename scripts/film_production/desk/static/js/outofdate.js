// barsheet: what a change left behind, one line for each cause (For you, the film's page and the world's). A text written
// before what it follows, a value set by hand that the plan does not have, a length that no longer fits, a voice that is
// missing. Claude rewrites the texts in one turn; the server reads the list again when that turn begins. A take that was
// made before a change is never in it: it says on its own page what it was made from.

import { act, byAi } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, attempt } from "./ui.js";
import { itemHref } from "./form.js";
import { stepHref } from "./nav.js";
import { flag } from "./kinds.js";
import { sizeWords } from "./words.js";
import { say, told, titleOf, withNames, inWords, known as named } from "./names.js";
import { ai, whyNot } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const known = new Map(); // world|film -> the last answer, shown at once while it is read again

const TEXTS = { beats: ["beats list", "beats lists"], plan: ["shot plan", "shot plans"], prompt: ["prompt", "prompts"], script: ["script", "scripts"], story: ["idea", "ideas"] };
const list = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
const dot = (s) => (/[.!?]$/.test(s) ? s : `${s}.`);

function row(title, sub, acts, tip = "", is = flag("ready", "Behind a change", { drawn: "stale" })) {
  return h("div", { class: "fl-row" }, is, h("div", { class: "fl-row-text", title: tip }, h("b", {}, title), sub ? h("span", { class: "muted" }, sub) : null), h("div", { class: "fl-row-acts" }, acts));
}

/** The press that says things still fit as they are; they then leave the list, and Activity can undo it. */
const leave = (L, items, again) => button(act("dismiss", "Leave it"), {
  kind: "small ghost", title: "It still fits as it is, and leaves this list",
  onClick: async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    for (const item of items) if (!(await attempt(() => api.set(L.project, { op: "still.right", item })))) break;
    b.disabled = false;
    again();
    if (L.ctx.refreshAll) L.ctx.refreshAll().catch(() => {});
  },
});

const ask = (L, label, text, title) => {
  const why = whyNot("");
  return button(byAi(label), { small: true, disabled: !!why, title: why || title, onClick: () => L.ctx.discuss("project", "The world's conversation", { mode: "do", text, send: true }) });
};

/** The rows of an out-of-date answer `d`. L: {project, ctx, film: {model}}; again(): read it anew after a press. */
export const behindRows = (L, d, again) => withNames(d.names, () => arr(d.films).flatMap((f) => filmRows(L, f, again)).concat(pictureRows(L, arr(d.pictures), again)));

function filmRows(L, f, again) {
  const open = (label, key) => h("a", { class: "btn small", href: itemHref(L.project, key, L.film.model, f.id) }, label);
  const out = [];
  const steps = arr(f.steps);
  if (steps.length) {
    const roots = steps.filter((s) => s.since);
    const causes = [...new Set(roots.flatMap((s) => (s.since.names || [s.since.what]).map((x) => say(x, s.scene))))];
    const kinds = [...new Set(steps.map((s) => s.kind))].map((k) => {
      const n = steps.filter((s) => s.kind === k).length;
      const w = TEXTS[k] || [k, k];
      return n === 1 ? `1 ${w[0]}` : `${n} ${w[1]}`;
    });
    out.push(row(causes.length ? `${cap(list(causes))} changed` : "Some texts are behind",
      `${list(kinds)} ${steps.length === 1 ? "was" : "were"} written before that.${f.press && f.press.n < f.press.of ? ` ${ai()} rewrites the first ${f.press.n} now.` : ""}`,
      [roots.length ? leave(L, roots.map((s) => s.key), again) : null,
        f.press ? ask(L, steps.length === 1 ? "Rewrite it" : "Rewrite them", f.press.message, `${ai()} writes each again, in order. The earlier ones stay. Nothing is started.`) : null],
      steps.map((s) => say(s.label)).join("\n")));
  }
  for (const x of arr(f.apart)) {
    out.push(row(`You changed what the shot plan of ${titleOf(`scene:${x.scene}`)} says`, dot(list(arr(x.why).map((w) => say(w, x.scene).replace(/\b(ecu|cu|mcu|ms|mls|ws|ews)\b/g, (s) => sizeWords(s).toLowerCase())))),
      [leave(L, [`scene:${x.scene}`], again), ask(L, "Update the plan", x.message, `${ai()} writes the plan again with your values in it`)]));
  }
  const voices = new Map();
  const short = new Set(arr(f.settle).filter((x) => x.kind === "length" && x.item.startsWith("job:")).map((x) => (named(x.item) || {}).scene)); // said by the run itself
  for (const x of arr(f.settle)) {
    if (x.kind === "length" && x.item.startsWith("scene:") && short.has(x.item.slice(6)) && /\bjobs run\b/.test(x.text || "")) continue;
    const voice = x.kind === "missing" && /^voice (.+)$/.exec(x.cause || "");
    if (voice) voices.set(voice[1], (voices.get(voice[1]) || 0) + 1);
    else if (x.kind === "length" && x.item.startsWith("job:")) {
      const n = /runs ([\d.]+) s; its shots span ([\d.]+) s/.exec(x.text || "");
      out.push(row(cap(inWords(x.item)), n ? `It makes ${n[1]} s, and its shots last ${n[2]} s now.` : dot(cap(told(x.text))), open("Open the run", x.item)));
    } else out.push(row(dot(cap(told(x.text))), "", open("Open it", x.item)));
  }
  for (const [who, n] of voices) out.push(row(`${who} has no voice`, `${n} spoken ${n === 1 ? "line waits" : "lines wait"} for it.`, h("a", { class: "btn small", href: stepHref(L.project, f.id, "assets", `voice:${who}`) }, "Add it"), "", flag("none", "No voice yet")));
  const guides = arr(f.held).filter((x) => x.act === "guide");
  if (guides.length) out.push(row(`${cap(list(guides.map((x) => say(x.label))))} ${guides.length === 1 ? "is" : "are"} from before a change`, "It is made again in a session with Claude Code.", leave(L, guides.map((x) => x.key), again)));
  return out;
}

const pictureRows = (L, pictures, again) => pictures.map((x) => row(dot(cap(told(x.text))), "Most still fit.",
  [leave(L, [x.item], again), h("a", { class: "btn small", href: itemHref(L.project, x.item, L.film.model) }, "Open it")]));

/** The section of a film's page (`fid`) or the world's; nothing while everything agrees. */
export function outOfDateSec(L, fid = null) {
  const key = `${L.project}|${fid || ""}`;
  const host = h("div", { dataset: { item: "out-of-date" } });
  let shown = null;
  const paint = (d) => {
    const sig = JSON.stringify(d);
    if (sig === shown) return;
    shown = sig;
    clear(host);
    if (!d.films) return void add(host, h("p", { class: "small faint" }, "What your changes left behind could not be read."));
    const rows = behindRows(L, d, read);
    if (rows.length) add(host, h("h2", {}, "Behind a change"), rows);
  };
  async function read() {
    let d;
    try {
      d = await api.outOfDate(L.project, fid);
    } catch {
      d = {}; // said in the section; the next read of the page asks again
    }
    if (d.films) known.set(key, d);
    paint(d);
  }
  if (known.has(key)) paint(known.get(key));
  else add(host, h("p", { class: "small faint" }, spinner()));
  read();
  return host;
}
