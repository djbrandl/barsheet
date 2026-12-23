// barsheet desk: one run panel for the four tool runs the director starts from the page: a local H3 render (a job), a
// Gemini review (an item, with the "review" or "arc" brief), a voice run (a scene's lines) and a still (a wanted picture
// on this PC). Prepare shows exactly what would run, its cost (megabytes sent, characters) and what past runs took. All
// but a review are prepared when the panel opens, so Start is the one press, with what is missing or changed beside it;
// the press that asks for a still starts it too when nothing stands against it. Then the running state from GET run, the
// end sentence, the tool's last line and a link to the result. A refusal is shown as the server's sentence.

import { api } from "./api.js";
import { h, add, clear, button, spinner, errorText, modal, confirmDialog, fmt } from "./ui.js";
import { itemHref } from "./form.js";

const POLL_MS = 2000;
const arr = (x) => (Array.isArray(x) ? x : []);
/** A list the server may send as one sentence (local prepare's `writes` is a string). */
const many = (x) => (Array.isArray(x) ? x : typeof x === "string" && x ? [x] : []);

const KIND = {
  local: {
    title: "Check local render",
    prepare: (p, it, mark) => api.localPrepare(p, { job: it.item, mark }),
    start: (p, q) => api.localStart(p, { quote: q.quote, confirm: q.job }),
    go: () => "Start the render",
    mine: (run, it) => run.job === it.item,
    link: (p, it, model) => [itemHref(p, `job:${it.item}`, model), "Open the job on Shots"],
  },
  review: {
    title: "Review with Gemini",
    prepare: (p, it) => api.reviewPrepare(p, { key: it.item, brief: it.brief || "review" }),
    start: (p, q) => api.reviewStart(p, { quote: q.quote }),
    mine: (run, it) => run.key === it.item,
    link: (p, it, model) => [itemHref(p, it.item, model), "Open the item and its reports"],
  },
  voice: {
    title: "Speak these lines",
    prepare: (p, it, mark) => api.voicePrepare(p, { scene: it.item, lines: it.lines, mark }),
    start: (p, q) => api.voiceStart(p, { quote: q.quote, confirm_chars: q.chars }),
    go: (q) => `Speak the lines: ${q.chars} characters`,
    mine: (run, it) => run.scene === it.item,
    link: (p, it, model) => [itemHref(p, `timeline:${it.item}`, model), "Open the scene's cut and its placed sounds"],
  },
  still: {
    title: "Make this picture on this PC",
    prepare: (p, it) => api.stillPrepare(p, { id: it.item, mark: it.mark, ...(it.n ? { n: it.n } : {}), ...(it.like ? { like: it.like } : {}) }),
    start: (p, q) => api.stillStart(p, { quote: q.quote, confirm: q.entry }),
    go: () => "Make the picture",
    stop: (p, it) => api.stillStop(p, { id: it.item }),
    mine: (run, it) => run.key === `library:${it.item}`,
    link: (p, it, model) => [itemHref(p, `library:${it.item}`, model), "Open the picture"],
  },
};

const RUN_WORDS = { local: "local render", review: "review", voice: "voice run", still: "picture", paid: "paid take" };

function refusal(host, e) {
  add(host, h("div", { class: "rn-refused", attrs: { role: "alert" } },
    h("div", { class: "red" }, errorText(e)),
    arr(e && e.lines).length ? h("pre", { class: "rn-lines" }, e.lines.join("\n")) : null));
}

/** A list for a fact's value, or the words for none. */
const listOr = (items, empty) => (items.length ? h("ul", { class: "rn-list" }, items.map((x) => h("li", {}, x))) : h("span", { class: "faint" }, empty));

/** The tool's own lines, in a closed disclosure under the facts. */
const toolLines = (lines) => (lines.length
  ? h("details", { class: "rn-tool" }, h("summary", {}, "The tool's own lines"), h("pre", { class: "rn-lines" }, lines.join("\n")))
  : null);

/**
 * What prepare quoted, the same for every kind and in the same order: what will run, on what, what it costs, what it
 * writes, any problems; then the details; then the tool's own lines, folded.
 */
const promptName = (p) => (p.v ? `prompt ${p.v}` : `the file ${p.path}`); // a file that is no version of the job's
/** "prompt v2" / "prompt v2, kept" / "no prompt yet", from a job's send facts. */
export function promptWords(prompt) {
  if (!prompt) return "no prompt yet";
  return `${promptName(prompt)}${prompt.kept ? ", kept" : ""}${prompt.exists === false ? " (the file is missing)" : prompt.matches_registered === false ? " (its file was edited after it was saved)" : ""}`;
}

/**
 * The rows of what a run sends, from fp's send facts: the prompt and every file with its size, a file added or changed
 * since the last take (or since the prompt was written) marked. `plain`: facts only (a review sends its own files).
 */
export function sendsRows(sends, { plain = false } = {}) {
  if (!sends) return [];
  const files = arr(sends.files);
  const total = files.reduce((n, f) => n + (Number(f.bytes) || 0), 0);
  const fileRow = (f) => {
    const mark = plain ? "" : f.changed_since === true ? `added or changed since ${(sends.since && sends.since.what) || "the last take"}`
      : f.changed === true ? (f.exists === false ? "missing on disk" : "differs from the file as registered") : "";
    return [
      `${f.role}${f.ref ? ` ${f.ref}` : ""}: ${f.path || "no file"}${f.bytes !== null && f.bytes !== undefined ? `, ${fmt.bytes(f.bytes)}` : ""}`,
      mark ? h("span", { class: "rn-mark" }, ` (${mark})`) : null,
    ];
  };
  return [
    ["Prompt", plain && sends.prompt ? promptName(sends.prompt) : promptWords(sends.prompt)],
    ["What will be sent", files.length
      ? [listOr(files.map(fileRow), ""), h("div", { class: "small muted" }, `${files.length} ${files.length === 1 ? "file" : "files"}, ${fmt.bytes(total)} in all`)]
      : h("span", { class: "faint" }, "nothing: this run sends no files")],
  ];
}

/** What is missing or changed before a run, beside the button that starts it: said, never in the way. */
export function missingView(notices) {
  return arr(notices).length ? h("div", { class: "rn-missing small" }, h("b", {}, "Missing or changed (the run starts all the same)"), listOr(arr(notices).map(String), "")) : null;
}

/** The facts of a quote, as rows [label, value]; a null row is left out. Shared with the paid take on Shots. */
export const quoteFacts = (rows) => h("dl", { class: "kv rn-facts" }, rows.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
export { listOr };

const ROUTE_WORDS = { "fal-seedance": "fal", replicate: "Replicate", wavespeed: "WaveSpeed" };
/** The provider a paid route goes to, by its name. */
export const routeWords = (route) => ROUTE_WORDS[route] || route || "the provider";

/** The Time row, the same on every press that runs long: what past runs like it took, or that there is none. */
export const timeRow = (said, label = "Time") => (said ? [label, said] : null);

/** The film's budget with a take's price added, as a row; the budget informs, the job's cap is what refuses. */
export function budgetRow(b) {
  if (!b) return null;
  if (b.usd === null) return ["Film's budget", `none set; ${fmt.money(b.spent)} spent on ${b.title || b.film} so far`];
  const words = `${fmt.money(b.after)} of ${fmt.money(b.usd)} with this take (${fmt.money(b.spent)} spent so far${b.unpriced ? `, ${b.unpriced} not priced` : ""})`;
  return ["Film's budget", words];
}
/** The row of the press that spends, under the line that says the take goes over the film's budget: in sight, never folded. */
export const paidRow = (b, ...press) => [b && b.over ? h("div", { class: "rev-line red", attrs: { role: "status" } }, budgetOver(b)) : null,
  h("div", { class: "row wrap" }, press)];
export const budgetOver = (b) => `This take goes ${fmt.money(b.over)} over the budget of ${b.title || b.film}.`;

/** A look in words: its id and name, and where it comes from. */
export function lookWords(look) {
  const name = [look.id, look.title].filter(Boolean).join(" ");
  const from = { picture: "chosen for this picture", like: `as ${look.of} was made`, film: `the look of film ${look.of}`, world: "the world's default" }[look.source];
  return [name, from].filter(Boolean).join(", ");
}

/** What the check of a Krea prompt against the guide found: each field that fails by name, then what is worth a look. */
export function checkRows(rows) {
  const all = arr(rows);
  if (!all.length) return h("span", { class: "muted" }, "nothing in the prompt goes against it");
  return h("div", {}, all.map((x) => h("div", { class: x.note ? "muted" : "amber" }, `${x.label}: ${x.says.slice(0, 1).toLowerCase()}${x.says.slice(1)}`)));
}

function quoteView(kind, q) {
  const facts = quoteFacts;
  const writes = typeof q.writes === "string" ? q.writes : many(q.writes).join("; ");
  const tail = [
    ["What it writes", writes || h("span", { class: "faint" }, "nothing listed")],
    ["Problems", many(q.problems).length ? h("div", { class: "amber" }, listOr(many(q.problems).map(String), "")) : h("span", { class: "muted" }, "none found")],
    ...sendsRows(q.sends),
  ];
  // the tool's whole sentence about what it writes stays with its own lines, folded
  const detail = q.writes_detail ? [`writes: ${q.writes_detail}`] : [];
  if (kind === "local") {
    return [
      facts([
        ["What will run", `the local H3 render of job ${q.job || ""}${q.mode ? `, ${q.mode}` : ""}${q.grade ? `, meant as a ${q.grade}` : ""}`],
        ["On", `this PC's ComfyUI${q.target ? ` (target ${q.target})` : ""}`],
        ["Cost", "no charge: it runs on this PC's GPU"],
        timeRow(q.time),
        q.minutes ? ["The runner's own figure", String(q.minutes).replace(/^GPU budget:\s*/, "")] : null,
        ...tail,
      ]),
      toolLines([...detail, ...arr(q.lines).map(String)]),
    ];
  }
  if (kind === "still") {
    const s = q.settings || {};
    return [
      facts([
        ["Picture", [q.choose ? (q.n > 1 ? `${q.n} pictures to choose from, for ` : "one picture to choose from, for ") : "", q.about || q.entry, q.changed ? h("div", { class: "amber" }, "Its words or look changed since the page was read. This is what they are now.") : null]],
        ["Cost", "none: it is made on this PC"],
        timeRow(q.time),
        ["Look", lookWords(q.look || {})],
        ["Settings", [s.build, s.size, `${s.steps} steps`, `CFG ${s.cfg}`, s.sampler, s.scheduler, ...arr(s.also), `seed ${q.seed}`].filter(Boolean).join(", ")],
        arr(s.loras).length ? ["LoRAs", listOr(s.loras.map((x) => `${x.name} ${x.strength}`), "")] : null,
        ["Prompt, as sent", h("div", { class: "as-madewords" }, q.prompt || "")],
        q.edit ? null : ["Krea guide", checkRows(q.check)],
        q.negative ? ["Negative prompt", h("div", { class: "as-madewords" }, q.negative)] : null,
        ["References", [q.edit ? `the picture it changes, ${q.edit.path}` : "", q.start ? `it starts from ${q.start.of}, ${q.start.path}, and repaints ${Math.round(q.start.denoise * 100)} % of it` : ""].filter(Boolean).join("; ") || "none: only the words are sent"],
        many(q.problems).length ? tail[1] : null,
      ]),
    ];
  }
  if (kind === "review") {
    const files = arr(q.files);
    return [
      facts([
        ["What will run", `a Gemini ${q.brief_kind || q.brief || "review"} of ${q.key || ""}`],
        ["On", files.length ? "Gemini (Google): the files below are uploaded" : "Gemini (Google)"],
        ["Cost", `no charge: it uses the plan's allowance. ${files.length ? `${q.total_size} uploaded to Google, ${files.length} ${files.length === 1 ? "file" : "files"}` : "Nothing is uploaded: this review sends no files"}`],
        timeRow(q.time),
        ["What it writes", writes || "a report registered on the item"],
        files.length ? ["Files sent", listOr(files.map((f) => `${f.name}: ${f.size}${f.proxy ? ", as a proxy" : ""}`), "")] : null,
        ...(q.sends ? [["The job's sends", h("div", { class: "small muted" }, "for reference; a review only uploads the files above")], ...sendsRows(q.sends, { plain: true })] : []),
      ]),
      toolLines(detail),
    ];
  }
  const lines = arr(q.lines);
  const skipped = many(q.skipped).map((x) => (typeof x === "string" ? x : `${x.id || ""} ${x.why || x.reason || ""}`.trim()));
  return [
    facts([
      ["What will run", lines.length ? `${lines.length} ${lines.length === 1 ? "line" : "lines"} of scene ${q.scene || ""} spoken` : `no line of scene ${q.scene || ""} is spoken`],
      ["On", `ElevenLabs${q.model ? `, model ${q.model}` : ""}`],
      ["Cost", `${q.chars ? `${q.chars} characters of the account's allowance` : "Nothing is sent: no characters to speak"}${q.left ? `; left on it: ${String(q.left).replace(/\s*\([^()]*\)$/, "")}` : ""}`],
      timeRow(q.time),
      ...tail,
      lines.length ? ["Lines", listOr(lines.map((ln) => [
        h("span", { class: "mono" }, ln.id), ` ${ln.who}: "${ln.text || ""}", ${ln.voice_name || "no voice"}, ${ln.chars} characters`,
        ln.at_s !== null && ln.at_s !== undefined ? ` at ${fmt.tc(ln.at_s)}` : "", ln.file ? `, to ${ln.file}` : ""]), "")] : null,
      skipped.length ? ["Skipped", listOr(skipped, "")] : null,
    ]),
    toolLines(detail),
  ];
}

/**
 * runPanel(ctx, {kind: local|review|voice|still, item: job id | item key | scene id | library id, brief?, lines?, label?}) ->
 * {el, stop()}. Nothing runs until the director presses Start. `press` (a still): the panel was opened by the press that
 * makes it, so it starts when the server says one press is enough (one_press in desk/runs.py). `done(run)`: called in place
 * of the last lines when the run that goes here made all it was asked for.
 */
export function runPanel(ctx, it) {
  const K = KIND[it.kind];
  const project = ctx.project;
  const body = h("div", { class: "rn-body" });
  const el = h("div", { class: "rn" }, body);
  const S = { phase: "idle", quote: null, run: null, error: null, timer: 0, tick: 0, elapsedEl: null, other: null, model: null, stopping: false };

  const alive = () => el.isConnected || S.phase === "idle"; // before it is placed, it is still alive

  /** Whether the picture this panel is for is made: one entry, one picture. An earlier run's was undone since, and one of
      several to choose from fills nothing. */
  const filled = () => it.kind === "still" && S.phase === "ended" && !S.earlier && !!S.run && S.run.state === "done" && !S.run.n;
  /** "02:31" since the run started (by the server's start time), or "" when it gave none. */
  function elapsedText() {
    const t0 = S.run && S.run.started ? Date.parse(S.run.started) : NaN;
    if (Number.isNaN(t0)) return "";
    const sec = Math.max(0, Math.floor((Date.now() - t0) / 1000));
    const hh = Math.floor(sec / 3600);
    const mm = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
    const ss = String(sec % 60).padStart(2, "0");
    return hh ? `${hh}:${mm}:${ss}` : `${mm}:${ss}`;
  }
  /** The running clock ticks every second between the two-second reads, only while the run goes and is on screen. */
  function clock() {
    const want = S.phase === "running" && el.isConnected;
    if (want && !S.tick) {
      S.tick = setInterval(() => {
        if (S.phase !== "running" || !el.isConnected) {
          clearInterval(S.tick);
          S.tick = 0;
        } else if (S.elapsedEl) S.elapsedEl.textContent = elapsedText();
      }, 1000);
    }
  }

  function paint() {
    const keepFocus = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.rn : null;
    clear(body);
    if (S.other) add(body, h("p", { class: "small amber" }, S.other));
    if (S.earlier && S.run && S.phase !== "ended") add(body, h("p", { class: "small muted" }, `The last ${RUN_WORDS[it.kind]} here${S.run.ended ? `, ended ${fmt.datetime(S.run.ended)}` : ""}: ${S.run.outcome || S.run.state}`));
    if (S.phase === "running") {
      const since = elapsedText();
      S.elapsedEl = since ? h("span", { class: "mono" }, since) : null;
      add(body, h("div", { class: "rn-state", attrs: { role: "status" } }, spinner(),
        it.kind === "still" ? [S.run.n > 1 ? ` The pictures are being made, ${S.run.made || 0} of ${S.run.n} so far` : " The picture is being made", since ? [": ", S.elapsedEl] : "."]
          : since ? [` The ${RUN_WORDS[it.kind]} is going: `, S.elapsedEl, " elapsed."] : ` The ${RUN_WORDS[it.kind]} is going.`),
        h("p", { class: "small muted" }, it.kind === "still" ? "It goes on when you close this." : "Closing this panel does not stop the run."),
        K.stop ? h("div", { class: "row" }, stopButton()) : null);
      if (S.error) refusal(body, S.error);
    } else if (S.phase === "ended" && S.run) {
      const r = S.run;
      const [href, words] = K.link(project, it, S.model);
      const own = [r.said ? `last line: ${r.said}` : "", r.report ? `report: ${r.report}` : "", r.log ? `log: ${r.log}` : ""].filter(Boolean);
      add(body,
        S.earlier ? h("div", { class: "small muted" }, `The last ${RUN_WORDS[it.kind]} here${r.ended ? `, ended ${fmt.datetime(r.ended)}` : ""}:`) : null,
        h("div", { class: `rn-end ${r.state === "done" ? "" : "amber"}`, attrs: { role: "status" } }, r.outcome || r.state),
        href && (it.kind !== "still" || r.state === "done") ? h("div", {}, h("a", { class: "btn small", href }, words)) : null, // no picture, nothing to open
        toolLines(own));
    }
    if ((S.phase === "idle" || S.phase === "ended" || S.phase === "refused") && !filled() && !S.opening) {
      const prep = button(S.phase === "idle" ? "Prepare" : "Prepare again", { kind: "primary small", onClick: () => prepare() });
      prep.dataset.rn = "prepare";
      add(body,
        S.phase === "idle" ? h("p", { class: "small muted" }, `Prepare shows exactly what would run, what it costs and how long such runs took. Nothing starts until you press ${it.kind === "review" ? "Start and confirm" : "the button that starts it"}.`) : null,
        h("div", { class: "row" }, prep));
      if (S.error) refusal(body, S.error);
    }
    if (S.phase === "preparing" || S.opening) add(body, h("div", { class: "muted small" }, spinner(), " Preparing..."));
    if ((S.phase === "ready" || S.phase === "starting") && S.quote) {
      const q = S.quote;
      add(body, quoteView(it.kind, q));
      if (q.expires_s && it.kind === "review") add(body, h("p", { class: "small faint" }, `This quote holds for ${Math.round(q.expires_s / 60)} minutes.`));
      add(body, confirmRow());
      if (S.error) refusal(body, S.error);
    }
    clock();
    if (keepFocus) {
      const back = body.querySelector(`[data-rn="${keepFocus}"]`);
      if (back) back.focus();
    }
  }

  function stopButton() {
    const b = button(S.stopping ? "Stopping..." : "Stop", { small: true, title: "Takes this job out of ComfyUI; any other job there goes on", onClick: async () => {
      if (S.stopping) return;
      S.stopping = true;
      S.error = null;
      paint();
      try {
        await K.stop(project, it);
      } catch (e) {
        S.stopping = false;
        S.error = e;
        if (alive()) paint();
      }
    } });
    b.dataset.rn = "stop";
    if (S.stopping) b.setAttribute("aria-disabled", "true");
    return b;
  }

  function confirmRow() {
    if (S.phase === "starting") return h("div", { class: "muted small", attrs: { role: "status" } }, spinner(), " Starting...");
    if (it.kind === "review") {
      const go = button("Start the review", { kind: "primary small", onClick: () => start() });
      go.dataset.rn = "start";
      return h("div", { class: "row wrap" }, go, button("Cancel", { kind: "ghost small", onClick: () => { S.quote = null; S.phase = "idle"; S.error = null; paint(); } }));
    }
    const go = button(K.go(S.quote), { kind: "primary run-go", onClick: () => start() });
    go.dataset.rn = "start";
    const moved = arr(S.quote.changed);
    return h("div", { class: "rn-confirm" },
      moved.length ? h("div", { class: "rn-line amber", attrs: { role: "alert" } }, `Nothing was started, because this is not what was shown: ${moved.join("; ")}. Above is what it is now.`) : null,
      missingView(S.quote.notices),
      h("div", { class: "row wrap" }, go));
  }

  /** `press`: the press that opened the panel, which starts it too when nothing stands first; no later press does. */
  async function prepare(press = false) {
    if (S.phase === "preparing" || S.phase === "starting" || S.phase === "running") return;
    S.phase = "preparing";
    S.error = null;
    paint();
    try {
      S.quote = await K.prepare(project, it);
      S.phase = "ready";
    } catch (e) {
      S.quote = null;
      S.error = e;
      S.phase = "refused";
    }
    if (alive()) paint();
    if (press && S.phase === "ready" && S.quote.one_press && el.isConnected) await start(); // closed meanwhile: nothing starts
  }

  async function start() {
    if (S.phase !== "ready" || !S.quote) return;
    if (it.kind === "review") {
      const files = arr(S.quote.files);
      const yes = await confirmDialog({ title: "Start the review", text: `Send ${files.length} ${files.length === 1 ? "file" : "files"} (${S.quote.total_size}) to Gemini for a review of ${S.quote.key}? Time: ${S.quote.time}.`, confirmLabel: "Send for review" });
      if (yes !== true) return;
    }
    S.phase = "starting";
    S.earlier = false;
    S.error = null;
    paint();
    try {
      // the check again, against what this panel shows; a still's start does it itself, and keeps the seed that was shown
      if (it.kind === "local" || it.kind === "voice") {
        S.quote = await K.prepare(project, it, S.quote.mark);
        if (S.quote.changed.length) {
          S.phase = "ready";
          return paint();
        }
      }
      const res = await K.start(project, S.quote);
      S.run = res && res.run ? res.run : null;
      S.quote = null;
      S.phase = "running";
      S.stopping = false;
      paint();
      poll();
    } catch (e) {
      S.error = e;
      S.phase = it.kind === "review" ? "ready" : "refused"; // its check is spent: "Prepare again" is the way on
      paint();
    }
  }

  /** The run's state from GET run, every two seconds while it goes; the item's own run only. */
  async function poll() {
    clearTimeout(S.timer);
    if (!el.isConnected && S.phase !== "idle") return;
    let st;
    try {
      st = await api.run(project);
    } catch (e) {
      S.timer = setTimeout(poll, POLL_MS * 2);
      return;
    }
    const slot = st && st[it.kind] ? st[it.kind] : {};
    const run = slot.run && K.mine(slot.run, it) ? slot.run : null;
    const busy = slot.busy;
    S.other = null;
    if (run && run.state === "running") {
      S.run = run;
      S.phase = "running";
    } else if (run && (S.phase === "running" || S.phase === "idle")) {
      S.earlier = S.phase === "idle"; // read on opening: an earlier run, not one started here
      S.run = run;
      S.phase = "ended";
      S.error = null;
      if (!S.earlier && it.done && el.isConnected && run.state === "done" && (!run.n || run.made === run.n)) return void it.done(run);
    } else if (busy && S.phase !== "running") {
      S.other = `${(busy.kind || it.kind) === "still" ? "A picture is being made" : `A ${RUN_WORDS[busy.kind] || RUN_WORDS[it.kind]} is going`} for ${busy.project && busy.project !== project ? `the world ${busy.project}` : "this project"} (${String(busy.job || busy.key || busy.scene || "another item").replace(":", " ")}); a start now would be refused.`;
    }
    if (el.isConnected) paint();
    if (S.phase === "running" || busy) S.timer = setTimeout(poll, POLL_MS);
  }

  S.opening = !!it.press; // no "Prepare" to press meanwhile
  paint();
  // what this item's last run did, and whether a run of this kind is going now; read once on opening
  Promise.resolve().then(async () => {
    try { S.model = await api.model(project); } catch { S.model = null; }
    await poll();
    S.opening = false;
    if (it.kind !== "review" && !S.other && el.isConnected && !filled() && (S.phase === "idle" || S.earlier)) prepare(!!it.press);
    else if (it.press) paint();
  });
  return { el, stop: () => { clearTimeout(S.timer); clearInterval(S.tick); S.tick = 0; } };
}

/** A dialog holding one run panel. `title` defaults to the kind's own words; `it.closed()` when it closes. `it.told(run)`:
 * the run gave what was asked, so the dialog closes by itself and this says it; one that failed, was stopped or gave less stays. */
export function openRun(ctx, it) {
  const K = KIND[it.kind];
  const panel = runPanel(ctx, { ...it, done: it.told ? (run) => { m.close(); it.told(run); } : null });
  const m = modal({
    title: `${it.title || K.title}${it.label ? `: ${it.label}` : ""}`,
    body: panel.el,
    wide: true,
    onClose: () => { panel.stop(); if (it.closed) it.closed(); },
  });
  const first = panel.el.querySelector("[data-rn=prepare]");
  if (first) first.focus();
}

/** "Review with Gemini" for an item key (take, rung, shot, library, cast, location). */
export function reviewButton(ctx, key, label, { arc = false } = {}) {
  const b = [button("Review with Gemini", { small: true, title: "Prepare a Gemini review of this item: shows what would be sent first", onClick: () => openRun(ctx, { kind: "review", item: key, label }) })];
  if (arc) b.push(button("Read this clip as a story", { small: true, title: "A Gemini read of this clip's story arc", onClick: () => openRun(ctx, { kind: "review", item: key, brief: "arc", label, title: "Read this clip as a story" }) }));
  return b;
}

/** A READY entry from a turn: the button that opens that item's run panel at its Prepare step (paid: the job on Shots). */
export function readyButton(ctx, r) {
  const words = { review: "Review with Gemini", local: "Check local render", paid: "Check paid take", voice: "Speak these lines" }[r.kind];
  if (!words || typeof r.key !== "string") return null;
  const [kind, id] = [r.key.slice(0, r.key.indexOf(":")), r.key.slice(r.key.indexOf(":") + 1)];
  const label = r.label || r.key;
  // a job reads as its id ("Check local render: j1"); anything else as the server labels it
  const short = kind === "job" ? id : label;
  return button(`${words}: ${short}`, {
    kind: "primary small",
    title: "opens the check; nothing starts yet",
    onClick: () => {
      if (r.kind === "paid") return ctx.navigate(itemHref(ctx.project, `job:${id}`, null));
      if (r.kind === "local" && kind === "job") return openRun(ctx, { kind: "local", item: id, label });
      if (r.kind === "voice" && kind === "scene") return openRun(ctx, { kind: "voice", item: id, label });
      if (r.kind === "review") return openRun(ctx, { kind: "review", item: r.key, label });
      return null;
    },
  });
}
