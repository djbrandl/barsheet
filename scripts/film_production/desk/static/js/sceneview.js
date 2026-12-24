// barsheet: one scene, on one clock: its beats, the shots that show them, the runs that make the shots, and the takes
// that came. It stands on top of Storyboard, Runs and Pick, the same on each; the page under it is what is worked on.
// Cut has its scenes alone.
// What is chosen (a shot, or a job with its shots) is lit through every row. What is missing is a hole in its row, and
// pressing the hole is the way to fill it. Runs and Takes come in when the scene has some.

import { h, add } from "./ui.js";
import { titleOf, shortTitle, nameOf, numberOf } from "./names.js";
import { MODELS, sizeWords } from "./words.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const num = (x) => typeof x === "number" && Number.isFinite(x);
const round = (x) => Math.round(x * 100) / 100;

// ----------------------------------------------------------------------------- the clock
/** The shots end to end: on their own times when every one has them, else one after another by length. */
function shotsOnClock(shots, planned) {
  const timed = shots.length && shots.every((s) => arr(s.range_s).length === 2 && s.range_s.every(num) && s.range_s[1] > s.range_s[0]);
  if (timed) return shots.map((s) => ({ shot: s, a: s.range_s[0], b: s.range_s[1] }));
  const known = shots.map((s) => (num(s.dur_s) && s.dur_s > 0 ? s.dur_s : null));
  const left = (planned || 0) - known.reduce((sum, d) => sum + (d || 0), 0);
  const each = left > 0 && known.includes(null) ? left / known.filter((d) => d === null).length : 2;
  let at = 0;
  return shots.map((shot, i) => { const a = at; at += known[i] || each; return { shot, a, b: at }; });
}

/** Stretches of one run over the shots it makes: neighbours stand together. */
function piecesOf(ids, laid) {
  const out = [];
  laid.forEach((x, i) => {
    if (!ids.includes(x.shot.id)) return;
    const last = out[out.length - 1];
    if (last && last.i === i - 1) Object.assign(last, { b: x.b, i });
    else out.push({ a: x.a, b: x.b, i });
  });
  return out.map(({ a, b }) => ({ a: round(a), b: round(b) }));
}

/**
 * A scene laid out: {length, beats: [{beat, a, b}], loose (beats with no shot), shots: [{shot, a, b}], gaps (time with no
 * shot), lanes: [[{job, a, b, first}]], holes: [{a, b, shots}] (shots with no run), earlier (count)}.
 * scene: of the storyboard; jobs: the scene's, as the takes list has them. The first lane holds the runs that carry its
 * shots; a run that would replace one stands under it, and those it replaced under that when `earlier` asks for them.
 */
export function layScene(scene, jobs, { earlier = false } = {}) {
  const planned = num(scene.planned_s) && scene.planned_s > 0 ? scene.planned_s : 0;
  const shots = shotsOnClock(arr(scene.shots), planned);
  const end = shots.reduce((m, x) => Math.max(m, x.b), 0);
  const length = Math.max(planned, end) || arr(scene.beats).length || 1;
  // a shot with several beats shows them one after another; a beat over several shots runs through them
  const spans = new Map();
  for (const x of shots) {
    const ns = [...arr(x.shot.beats)].sort((p, q) => p - q);
    ns.forEach((n, i) => {
      const [a, b] = [x.a + ((x.b - x.a) * i) / ns.length, x.a + ((x.b - x.a) * (i + 1)) / ns.length];
      const was = spans.get(n);
      spans.set(n, was ? { a: Math.min(was.a, a), b: Math.max(was.b, b) } : { a, b });
    });
  }
  const all = arr(scene.beats);
  const beats = shots.length
    ? all.filter((b) => spans.has(b.n)).map((beat) => ({ beat, a: round(spans.get(beat.n).a), b: round(spans.get(beat.n).b) }))
    : all.map((beat, i) => ({ beat, a: round((length * i) / all.length), b: round((length * (i + 1)) / all.length) }));
  const gaps = [];
  let at = 0;
  for (const x of [...shots].sort((p, q) => p.a - q.a)) {
    if (x.a - at >= 0.5) gaps.push({ a: at, b: x.a });
    at = Math.max(at, x.b);
  }
  if (length - at >= 0.5) gaps.push({ a: at, b: length });

  const live = jobs.filter((j) => j.on_ladder && !j.replaces);
  const carrier = (id) => live.filter((j) => arr(j.shots).includes(id)).pop() || null;
  const lay = (job, ids) => {
    const own = piecesOf(ids, shots);
    const at_ = own.length ? own : [{ a: 0, b: num(job.duration_s) ? Math.min(length, job.duration_s) : length }];
    const widest = at_.reduce((w, p) => (p.b - p.a > w.b - w.a ? p : w));
    return at_.map((p) => ({ job, ...p, first: p === widest })); // its takes stand under its widest stretch
  };
  // a run whose shots all went to newer ones has nothing left in the first lane
  const lanes = [live.flatMap((j) => { const ids = arr(j.shots).filter((id) => carrier(id) === j); return ids.length ? lay(j, ids) : []; })];
  const under = (some) => {
    for (const j of some) {
      const mine = lay(j, arr(j.shots));
      const free = lanes.slice(1).find((lane) => mine.every((p) => lane.every((q) => p.b <= q.a || p.a >= q.b)));
      if (free) free.push(...mine);
      else lanes.push(mine);
    }
  };
  under([...live.filter((j) => !lanes[0].some((p) => p.job === j)), ...jobs.filter((j) => j.on_ladder && j.replaces)]);
  const old = jobs.filter((j) => !j.on_ladder);
  if (earlier) under(old);
  const holes = [];
  shots.forEach((x, i) => {
    if (carrier(x.shot.id)) return;
    const last = holes[holes.length - 1];
    if (last && last.i === i - 1) { last.b = x.b; last.i = i; last.shots.push(x.shot); }
    else holes.push({ a: x.a, b: x.b, i, shots: [x.shot] });
  });
  return { length, beats, loose: shots.length ? all.filter((b) => !spans.has(b.n)) : [], shots, gaps, lanes, holes: holes.map(({ a, b, shots: s }) => ({ a, b, shots: s })), earlier: old.length };
}

/** What a place lights: {shots, beats, jobs}, sets of ids; all empty when nothing in the scene is chosen. */
export function litBy(at, scene, jobs) {
  const job = jobs.find((j) => j.id === at.job) || null;
  const ids = at.shot ? [at.shot] : job ? arr(job.shots) : [];
  const shots = arr(scene.shots).filter((s) => ids.includes(s.id));
  return { shots: new Set(shots.map((s) => s.id)), beats: new Set(shots.flatMap((s) => arr(s.beats))), jobs: new Set(job ? [job.id] : []) };
}

/** A shot as it came in its run's take (the one in the cut, else the newest with a file): {file, n, at (seconds)}, or null. */
export function frameOf(job, shots, shot) {
  const takes = arr(job.takes).filter((t) => t.file && t.file.exists && t.file.url && t.file.kind === "video" && !t.failed);
  const take = takes.find((t) => t.verdict === "approved") || takes[takes.length - 1];
  if (!take || arr(shot.range_s).length !== 2) return null;
  const from = Math.min(...arr(shots).filter((s) => arr(job.shots).includes(s.id) && arr(s.range_s).length === 2).map((s) => s.range_s[0]));
  return { file: take.file, n: take.n, at: round(shot.range_s[0] - from + (shot.range_s[1] - shot.range_s[0]) * 0.4) };
}

// ----------------------------------------------------------------------------- the picture
const VERDICTS = { approved: "in the cut", rejected: "set aside", pending: "waits for you", superseded: "an earlier pick", retired: "put away" };
/** "in the cut", "waits for you": where a take stands, as every page says it. */
export const takeSays = (v) => VERDICTS[v || "pending"] || String(v);
const verdictOf = (v) => (v in VERDICTS ? v : v ? "none" : "pending");
const secs = (x) => String(Math.round(x * 10) / 10);

/** A row is one stop of the Tab key: Left and Right go along it. */
function oneStop(lane) {
  const all = [...lane.querySelectorAll("button")].sort((p, q) => parseFloat(p.style.left || 0) - parseFloat(q.style.left || 0));
  const hold = (b) => all.forEach((x) => { x.tabIndex = x === b ? 0 : -1; });
  if (all.length) hold(all.find((b) => b.classList.contains("shown")) || all.find((b) => b.classList.contains("lit")) || all[0]);
  lane.addEventListener("keydown", (e) => {
    const dir = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    const to = dir && all[all.indexOf(document.activeElement) + dir];
    if (!dir) return;
    e.preventDefault();
    e.stopPropagation(); // on Pick these keys step the player
    if (!to) return;
    hold(to);
    to.focus();
  });
  return lane;
}

/**
 * opts: {scenes: [{id, name}], lampOfScene(id), scene (of the storyboard), jobs, at ({scene, shot, job}), take (the one shown),
 * lampOf(job id), step, earlier (bool), keep (they cannot be hidden now), end (nodes at the bar's right end)} and what a press does: onScene(id),
 * onShot(shot), onJob(job), onTake(job, n), onNoShot(gap), onNoRun(shots), onLoose(), onEarlier(), onAddScene(). The row that
 * holds the open thing has its name in ink; more: {row name: [words, title, press]}, what adds one more to it; the open thing itself is `chosen`, what belongs to it is lit.
 */
export function sceneView(o) {
  const { scene, jobs, at } = o;
  const V = layScene(scene, jobs, { earlier: o.earlier });
  const lit = litBy(at, scene, jobs);
  const pos = (x) => ({ left: `${(x.a / V.length) * 100}%`, width: `${((x.b - x.a) / V.length) * 100}%` });
  /** One thing on the clock. */
  const chosen = { storyboard: at.shot ? "Shots" : "", shots: "Runs", pick: "Takes" }[o.step] || "";
  const cell = (x, { key, cls = "", title, on = false, open = false, press }, ...inside) => h("button", {
    type: "button", class: `sv-cell ${cls}${on ? " lit" : ""}${open ? " chosen" : ""}`, style: pos(x), title, dataset: { key },
    attrs: { "aria-label": title, ...(cls.includes("hole") ? {} : { "aria-pressed": on ? "true" : "false" }) }, on: { click: press },
  }, inside);
  const said = new Set();
  /** The press at the end of a row that adds one more of what is in it; once for each name. */
  const oneMore = (name) => {
    const m = !said.has(name) && o.more && o.more[name];
    said.add(name);
    return m ? h("button", { type: "button", class: "sv-more", title: m[1], dataset: { key: `sv:more:${name}` }, on: { click: m[2] } }, m[0]) : h("span", {});
  };
  const row = (name, cls, inside) => h("div", { class: `sv-row ${cls}`, attrs: { role: "group", "aria-label": name } },
    h("div", { class: `sv-label${name === chosen ? " now" : ""}` }, name), oneStop(h("div", { class: "sv-lane" }, inside)), oneMore(name));
  const lamp = (l) => (l ? h("span", { class: `fs-lamp ${l[0]}`, title: l[1] }) : null);

  const shotCell = (x) => {
    const s = x.shot;
    const p = s.pictures || {};
    const pic = [p.board && p.board.file, p.still, arr(p.previs)[0]].find((f) => f && f.exists && f.url && f.kind === "image");
    const run = jobs.filter((j) => j.on_ladder && !j.replaces && arr(j.shots).includes(s.id)).pop();
    const came = !pic && run ? frameOf(run, scene.shots, s) : null; // with no picture of its own, as it came in a take
    return cell(x, { key: `sv:shot:${s.id}`, cls: "sv-shot", on: lit.shots.has(s.id), open: chosen === "Shots" && at.shot === s.id, press: () => o.onShot(s), title: `${titleOf(`shot:${s.id}`)}, ${secs(x.a)} to ${secs(x.b)} s${s.size ? `, ${sizeWords(s.size)}` : ""} (${s.short})` },
      pic ? h("img", { src: pic.url, alt: "", loading: "lazy" }) : came ? h("video", { src: `${came.file.url}#t=${came.at}`, preload: "metadata", muted: true, tabindex: "-1", attrs: { "aria-hidden": "true" } }) : null,
      h("span", { class: "sv-two" }, h("b", {}, shortTitle(`shot:${s.id}`)), h("small", {}, sizeWords(s.size))));
  };
  const jobCell = (x) => {
    const j = x.job;
    const old = !j.on_ladder;
    const l = o.lampOf(j.id);
    const key = `job:${j.id}`;
    const made = arr(j.shots).filter((id) => shotAt.has(id)).map((id) => shotAt.get(id));
    const makes = made.length === V.shots.length && made.length > 1 ? "the whole scene" : made.length ? `${made.length === 1 ? "shot" : "shots"} ${made.join(", ")}` : "no shots yet";
    const said = [nameOf(key).toLowerCase() === makes || /^Shots? \d/.test(nameOf(key)) ? "" : `makes ${makes}`, MODELS[j.target] || "", j.prompt || j.target === "own" ? "" : "no prompt yet"].filter(Boolean).join(", ");
    return cell(x, { key: `sv:job:${j.id}:${x.a}`, cls: `sv-job${old ? " old" : ""}`, on: lit.jobs.has(j.id), open: chosen === "Runs" && at.job === j.id, press: () => o.onJob(j),
      title: [titleOf(key), said, old ? "earlier: a newer run makes its shots now" : "", l ? l[1] : "", `(${j.id})`].filter(Boolean).join(", ") },
      lamp(l), h("span", {}, h("b", {}, shortTitle(key)), said ? `, ${said}` : ""));
  };
  const takesUnder = (x) => (x.first && arr(x.job.takes).length ? h("div", { class: `sv-takes${x.job.takes.length * 130 > ((x.b - x.a) / V.length) * 900 ? " tight" : ""}`, style: pos(x) }, x.job.takes.map((t) => {
    const v = verdictOf(t.verdict);
    const shown = !!o.take && o.take.job === x.job.id && o.take.n === t.n;
    const key = `take:${x.job.id}/${t.n}`;
    const state = t.failed ? "failed" : VERDICTS[v] || t.verdict;
    const words = `${titleOf(key)}: ${state}`;
    const file = t.file && t.file.exists && t.file.url && t.file.kind === "video" ? t.file : null;
    return h("button", { type: "button", class: `sv-take${shown ? " shown" : ""}${lit.jobs.has(x.job.id) ? " lit" : ""}`, title: words, dataset: { key: `sv:take:${x.job.id}/${t.n}` },
      attrs: { "aria-label": words, "aria-pressed": shown ? "true" : "false" }, on: { click: () => o.onTake(x.job, t.n) } }, file ? h("video", { src: `${file.url}#t=1`, preload: "metadata", muted: true, tabindex: "-1", attrs: { "aria-hidden": "true" } }) : null,
      h("span", { class: "sv-two" }, h("b", {}, shortTitle(key)), h("small", { class: v === "pending" && !t.failed ? "you" : "" }, state)));
  })) : null);

  const shotAt = new Map(V.shots.map((x) => [x.shot.id, (numberOf(`shot:${x.shot.id}`).match(/\d+/) || [""])[0]]));
  const rows = [];
  {
    const none = arr(scene.beats).length ? null : h("span", { class: "sv-none" }, "no beats yet");
    rows.push(row("Beats", "sv-beats", none || V.beats.map((x) => cell(x, { key: `sv:beat:${x.beat.n}`, cls: "sv-beat", on: lit.beats.has(x.beat.n), title: `Beat ${x.beat.n}: ${x.beat.text || ""}`,
      press: () => { const s = arr(scene.shots).find((y) => arr(y.beats).includes(x.beat.n)); if (s) o.onShot(s); else o.onLoose(); } },
    h("span", {}, `${x.beat.n}. ${x.beat.text || ""}`)))));
  }
  rows.push(row("Shots", "sv-shots", [V.shots.map(shotCell),
    V.gaps.map((g) => cell(g, { key: `sv:gap:${g.a}`, cls: "hole", title: `${secs(g.a)} to ${secs(g.b)} s: no shot yet. Add one`, press: () => o.onNoShot(g) }, h("span", {}, "no shot yet")))]));
  if (scene.shots.length || jobs.length) {
    const taken = V.lanes.some((lane) => lane.some((x) => arr(x.job.takes).length));
    V.lanes.forEach((lane, i) => {
      rows.push(row("Runs", `sv-runs${i ? " more" : ""}`, [lane.map(jobCell), i ? null : V.holes.map((g) => cell(g, {
        key: `sv:hole:${g.shots[0].id}`, cls: "hole", title: `${g.shots.map((s) => titleOf(`shot:${s.id}`)).join(", ")}: no run yet. Add one`, press: () => o.onNoRun(g.shots) }, h("span", {}, "no run yet")))]));
      if (lane.some((x) => arr(x.job.takes).length)) rows.push(row("Takes", `sv-takerow${i ? " more" : ""}`, lane.map(takesUnder)));
      else if (!i && !taken && jobs.length) rows.push(row("Takes", "sv-takerow bare", h("span", { class: "sv-none" }, "no takes yet")));
    });
  }

  const tab = (s) => {
    const on = s.id === scene.id;
    return h("button", { type: "button", class: `sv-tab${on ? " on" : ""}`, dataset: { key: `sv:scene:${s.id}` }, attrs: on ? { "aria-current": "true" } : {}, on: { click: () => o.onScene(s.id) } }, lamp(o.lampOfScene(s.id)), titleOf(`scene:${s.id}`));
  };
  const note = (words, press, key) => h("button", { type: "button", class: "sv-note", dataset: { key }, on: { click: press } }, words);
  const el = h("section", { class: "sv", attrs: { "aria-label": `The scene ${scene.name || scene.id}` } },
    h("div", { class: "sv-bar" },
      h("nav", { class: "sv-tabs", attrs: { "aria-label": "Scenes" } }, o.scenes.map(tab),
        h("button", { type: "button", class: "sv-tab add", dataset: { key: "sv:add" }, on: { click: () => o.onAddScene() } }, "+ Scene")),
      o.step !== "cut" && V.loose.length ? note(`${V.loose.length} ${V.loose.length === 1 ? "beat has" : "beats have"} no shot yet`, () => o.onLoose(), "sv:loose") : null,
      o.step !== "cut" && V.earlier && !o.keep ? note(o.earlier ? "Hide earlier runs" : `${V.earlier} earlier ${V.earlier === 1 ? "run" : "runs"}`, () => o.onEarlier(), "sv:earlier") : null,
      h("span", { class: "spacer" }), o.end || null));
  if (o.step === "cut") return el; // Cut has these rows on its own clock
  return add(el, h("div", { class: "sv-scroll" }, h("div", { class: "sv-rows", style: { minWidth: `${172 + Math.max(V.shots.length, 1) * 64}px` } }, rows)));
}
