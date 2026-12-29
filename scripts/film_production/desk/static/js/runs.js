// barsheet desk: one run panel for three of the tool runs the director starts from the page: a local H3 render (a job), a
// voice run (a scene's lines) and a still (a wanted picture on this PC); a Gemini review has its own (reviewpanel.js).
// Check shows exactly what would run, its cost (characters) and what past runs took. All are prepared when the panel
// opens, so Start is the one press, with what is missing or changed beside it; the press that asks for a still starts it
// too when nothing stands against it. Then the running state from GET run, the end sentence, the tool's last line and a
// link to the result. A refusal is shown as the server's sentence.

import { act, sign } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, errorText, modal, fmt } from "./ui.js";
import { itemHref } from "./form.js";
import { unsavedIn } from "./shootstate.js";
import { goesOn } from "./arrivals.js";
import { reviewPanel } from "./reviewpanel.js";
import { told, say, titleOf, nameOf, inWords, numberOf } from "./names.js";
import { PAYS } from "./words.js";

const POLL_MS = 2000;
const arr = (x) => (Array.isArray(x) ? x : []);
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
/** A list the server may send as one sentence (local prepare's `writes` is a string). */
const many = (x) => (Array.isArray(x) ? x : typeof x === "string" && x ? [x] : []);

const KIND = {
  local: {
    title: "Check local render",
    prepare: (p, it, mark) => api.localPrepare(p, { job: it.item, mark }),
    start: (p, q) => api.localStart(p, { quote: q.quote, confirm: q.job }),
    stop: (p, it) => api.localStop(p, { job: it.item }),
    go: () => "Start the Render",
    mine: (run, it) => run.job === it.item,
    link: (p, it, model) => [itemHref(p, `job:${it.item}`, model), "Open the Take"],
  },
  voice: {
    title: "Speak these lines",
    prepare: (p, it, mark) => api.voicePrepare(p, { scene: it.item, lines: it.lines, mark }),
    start: (p, q) => api.voiceStart(p, { quote: q.quote, confirm_chars: q.chars }),
    go: (q) => `Speak the Lines: ${q.chars} Characters`,
    mine: (run, it) => run.scene === it.item,
    link: (p, it, model) => [itemHref(p, `timeline:${it.item}`, model), "Open the scene's cut and its placed sounds"],
  },
  still: {
    title: "Make this picture",
    prepare: (p, it) => api.stillPrepare(p, { id: it.item, mark: it.mark, ...(it.n ? { n: it.n } : {}), ...(it.like ? { like: it.like } : {}), ...(it.film ? { film: it.film } : {}) }),
    start: (p, q, it) => api.stillStart(p, { quote: q.quote, confirm: q.entry, ...(it.shot ? { shot: it.shot } : {}) }), // shot: the press was on that shot itself
    go: (q) => (q.list ? `Make ${q.n === 1 ? "It" : `All ${q.n}`}` : !q.paid ? "Make the Picture" : q.bring ? "Bring It In, for Nothing" : `Make ${q.n > 1 ? `${q.n} Pictures` : "the Picture"}: ${cents(q.usd)}`),
    stop: (p, it) => api.stillStop(p, { id: it.item }),
    mine: (run, it) => run.key === `library:${it.item}`,
    link: (p, it, model) => (LISTS.includes(it.item) ? [null] : [itemHref(p, `library:${it.item}`, model), "Open the picture"]),
  },
};

const LISTS = ["all", "rough"]; // in place of a library entry: many pictures as one run (desk/runs.py)

/** A price of a few cents, with no more figures than it has. */
export const cents = (usd) => (typeof usd === "number" ? `$${usd.toFixed(4).replace(/0{1,2}$/, "")}` : "not known");

const RUN_WORDS = { local: "local render", voice: "voice run", still: "picture", paid: "paid video" };

function refusal(host, e) {
  const more = arr(e && e.lines).filter((x) => x.trim() !== errorText(e).trim()); // the reason once
  add(host, h("div", { class: "rn-refused", attrs: { role: "alert" } },
    h("div", { class: "red" }, errorText(e)),
    more.length ? h("pre", { class: "rn-lines" }, more.join("\n")) : null));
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
 * since the last take (or since the prompt was written) marked. `plain`: facts only.
 */
export function sendsRows(sends, { plain = false } = {}) {
  if (!sends) return [];
  const files = arr(sends.files);
  const total = files.reduce((n, f) => n + (Number(f.bytes) || 0), 0);
  const fileRow = (f) => {
    const mark = plain ? "" : f.changed_since === true ? `added or changed since ${(sends.since && sends.since.what) || "the last version"}`
      : f.changed === true ? (f.exists === false ? "missing on disk" : "differs from the file as registered") : "";
    return [
      `${f.says ? cap(say(f.says)) : f.ref ? nameOf(`library:${f.ref}`) : `${f.role}: ${f.path ? f.path.split("/").pop() : "no file"}`}${f.bytes !== null && f.bytes !== undefined ? `, ${fmt.bytes(f.bytes)}` : ""}`,
      mark ? h("span", { class: "rn-mark" }, ` (${mark})`) : null,
    ];
  };
  const after = goesOn(sends) ? h("div", { class: "small warn" }, goesOn(sends)) : null;
  return [
    ["Prompt", plain && sends.prompt ? promptName(sends.prompt) : promptWords(sends.prompt)],
    sends.prompt && sends.prompt.as_sent ? ["Prompt, as sent", h("div", { class: "as-madewords" }, sends.prompt.as_sent)] : null,
    ["What will be sent", files.length
      ? [listOr(files.map(fileRow), ""), h("div", { class: "small muted" }, `${files.length} ${files.length === 1 ? "file" : "files"}, ${fmt.bytes(total)} in all`), after]
      : [h("span", { class: "faint" }, "nothing: this take sends no files"), after]],
  ];
}

/** What is missing or changed before a run, beside the button that starts it: said, never in the way. */
export function missingView(notices) {
  return arr(notices).length ? h("div", { class: "rn-missing small" }, h("b", {}, "Missing or changed (it starts all the same)"), listOr(arr(notices).map((x) => told(String(x))), "")) : null;
}

/** The facts of a quote, as rows [label, value]; a null row is left out. Shared with the paid take on Shoot. */
export const quoteFacts = (rows) => h("dl", { class: "kv rn-facts" }, rows.filter(Boolean).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));
export { listOr };

/** The provider a paid route goes to, by its name. */
export const routeWords = (route) => PAYS[route] || route || "the provider";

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
  const from = { picture: "chosen for this picture", like: `as ${look.of} was made`, film: `the recipe of film ${look.of}`, world: "the world's default" }[look.source];
  return [name, from].filter(Boolean).join(", ");
}

/** What the check of a Krea prompt against the guide found: each field that fails by name, then what is worth a look. */
export function checkRows(rows) {
  const all = arr(rows);
  if (!all.length) return h("span", { class: "muted" }, "nothing in the prompt goes against it");
  return h("details", {}, h("summary", {}, `It says nothing, or too little, of ${all.length} ${all.length === 1 ? "thing" : "things"} the guide asks for. It can be made all the same`),
    all.map((x) => h("div", { class: "muted" }, `${x.label}: ${x.says.slice(0, 1).toLowerCase()}${x.says.slice(1)}`)));
}

/** The pictures a list leaves out, each with why; those for other films together, last. */
export function leftWords(left) {
  const other = arr(left).filter((x) => x.kind === "film").length;
  return [...arr(left).filter((x) => x.kind !== "film").map((x) => `${x.label}: ${x.why}`), other ? `${other} for other films` : null].filter(Boolean);
}

function quoteView(kind, q) {
  const facts = quoteFacts;
  const writes = typeof q.writes === "string" ? q.writes : many(q.writes).join("; ");
  const tail = [
    ["What it writes", writes || h("span", { class: "faint" }, "nothing listed")],
    kind === "local" ? null : ["Problems", many(q.problems).length ? h("div", { class: "warn" }, listOr(many(q.problems).map(String), "")) : h("span", { class: "muted" }, "none found")],
    ...sendsRows(q.sends),
  ];
  // the tool's whole sentence about what it writes stays with its own lines, folded
  const detail = q.writes_detail ? [`writes: ${q.writes_detail}`] : [];
  if (kind === "local") {
    return [
      facts([
        ["What will run", `${titleOf(`job:${q.job}`)}, on H3`],
        ["On", `this PC's ComfyUI${q.target ? ` (target ${q.target})` : ""}`],
        ["Cost", "no charge: it runs on this PC's GPU"],
        timeRow(q.time),
        ...tail,
      ]),
      toolLines([...detail, ...arr(q.lines).map(String)]),
    ];
  }
  if (kind === "still" && q.list) {
    return [
      facts([
        ["Pictures", [q.changed ? h("div", { class: "warn" }, "What is wanted changed since the page was read. This is the list now.") : null, listOr(q.list.map((x) => `${x.label}, ${x.maker}${x.typed === undefined ? "" : x.typed ? ", with the prompt written for it" : ", from the shot's own words"}`), "none")]],
        ["Cost", `none: they are made on this PC${q.entry === "rough" ? "" : " and on your Google plan"}`],
        timeRow(q.time),
        many(q.problems).length ? tail[1] : null,
        arr(q.left).length ? ["Not part of it", listOr(leftWords(q.left), "")] : null,
      ]),
    ];
  }
  if (kind === "still" && q.maker) {
    const each = q.n > 1 ? `, ${cents(q.usd_each)} each` : "";
    return [
      facts([
        ["Picture", [q.choose ? (q.n > 1 ? `${q.n} pictures to choose from, for ` : "one picture to choose from, for ") : "", q.about || q.entry, q.changed ? h("div", { class: "warn" }, "What would be sent changed since the page was read. This is what it is now.") : null]],
        ["Cost", !q.paid ? `none: ${q.where}, within its limits` : q.bring ? `nothing: ${q.bring === 1 ? "it was" : `${q.bring} pictures were`} paid for already and did not arrive` : `${cents(q.usd)}${each}, by the prices of ${fmt.date(`${q.rates_date}T12:00:00`)}`],
        ["Made with", `${q.maker}, over ${q.provider}`],
        q.bring ? null : timeRow(q.time),
        q.bring ? null : ["Size", `${q.paid ? "" : "about "}${q.width} x ${q.height} (${q.size}, ${q.aspect})`],
        q.bring ? null : ["Prompt, as sent", h("div", { class: "as-madewords" }, q.prompt || "")],
        q.bring ? null : ["Pictures sent", listOr(arr(q.references).map((x) => `${x.what}: ${x.path.split("/").pop()}`), "none: only the words are sent")],
      ]),
    ];
  }
  if (kind === "still") {
    const s = q.settings || {};
    return [
      facts([
        ["Picture", [q.choose ? (q.n > 1 ? `${q.n} pictures to choose from, for ` : "one picture to choose from, for ") : "", q.about || q.entry, q.changed ? h("div", { class: "warn" }, "Its words or recipe changed since the page was read. This is what they are now.") : null]],
        ["Cost", "none: it is made on this PC"],
        timeRow(q.time),
        ["Recipe", lookWords(q.look || {})],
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
  const lines = arr(q.lines);
  const skipped = many(q.skipped).map((x) => (typeof x === "string" ? x : `${x.id || ""} ${x.why || x.reason || ""}`.trim()));
  return [
    facts([
      ["What will run", lines.length ? `${lines.length} ${lines.length === 1 ? "line" : "lines"} of ${inWords(`scene:${q.scene}`)}, spoken` : `No line of ${inWords(`scene:${q.scene}`)} is spoken`],
      ["On", `ElevenLabs${q.model ? `, model ${q.model}` : ""}`],
      ["Cost", `${q.chars ? `${q.chars} characters of the account's allowance` : "Nothing is sent: no characters to speak"}${q.left ? `; left on it: ${String(q.left).replace(/\s*\([^()]*\)$/, "")}` : ""}`],
      timeRow(q.time),
      ...tail,
      lines.length ? ["Lines", listOr(lines.map((ln) => [
        h("span", { class: "muted" }, numberOf(`line:${q.scene}/${ln.id}`)), ` ${ln.who}: "${ln.text || ""}", ${ln.voice_name || "no voice"}, ${ln.chars} characters`,
        ln.at_s !== null && ln.at_s !== undefined ? ` at ${fmt.tc(ln.at_s)}` : "", ln.file ? `, to ${ln.file}` : ""]), "")] : null,
      skipped.length ? ["Skipped", listOr(skipped, "")] : null,
    ]),
    toolLines(detail),
  ];
}

/**
 * runPanel(ctx, {kind: local|voice|still, item: job id | scene id | library id, lines?, label?}) ->
 * {el, stop()}. Nothing runs until the director presses Start. `press` (a still): the panel was opened by the press that
 * makes it, so it starts when the server says one press is enough (one_press in desk/runs.py). `against()` (a local take): what
 * the job itself has against a run, listed beside Start with the rest; `fix()`: the press that mends one of them, or null. `done(run)`: called in place
 * of the last lines when the run that goes here made all it was asked for. `page` ({facts, changed}): the panel stands on a page with a
 * bar (Shoot): what it would send goes into `facts`, and its presses are the bar's, from `now()` after each `changed()`.
 */
export function runPanel(ctx, it) {
  const K = KIND[it.kind];
  const project = ctx.project;
  const body = h("div", { class: "rn-body" });
  const el = h("div", { class: "rn" }, body);
  const S = { phase: "idle", quote: null, run: null, error: null, timer: 0, tick: 0, elapsedEl: null, other: null, model: null, stopping: false };

  /** Why a render of a take cannot start: what its form holds is not what would be made. */
  const unsaved = () => (it.kind === "local" ? unsavedIn(project, it.item) : "");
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
    if (it.page) return paintPage();
    const keepFocus = document.activeElement && body.contains(document.activeElement) ? document.activeElement.dataset.rn : null;
    clear(body);
    if (S.other) add(body, h("p", { class: "small warn" }, S.other));
    if (S.earlier && S.run && S.phase !== "ended") add(body, h("p", { class: "small muted" }, `The last ${RUN_WORDS[it.kind]} here${S.run.ended ? `, ended ${fmt.datetime(S.run.ended)}` : ""}: ${S.run.outcome || S.run.state}`));
    if (S.phase === "running") {
      const since = elapsedText();
      S.elapsedEl = since ? h("span", { class: "mono" }, since) : null;
      add(body, h("div", { class: "rn-state", attrs: { role: "status" } }, spinner(),
        it.kind === "still" ? [S.run.n > 1 ? ` The pictures are being made, ${S.run.made || 0} of ${S.run.n} so far` : " The picture is being made", since ? [": ", S.elapsedEl] : "."]
          : since ? [` The ${RUN_WORDS[it.kind]} is going: `, S.elapsedEl, " elapsed."] : ` The ${RUN_WORDS[it.kind]} is going.`),
        h("p", { class: "small muted" }, it.kind === "still" ? "It goes on when you close this." : "Closing this panel does not stop it."),
        K.stop && !(S.run.away && !(S.run.n > 1)) ? h("div", { class: "row" }, stopButton()) : null); // one that is asked for is on its way
      if (S.error) refusal(body, S.error);
    } else if (S.phase === "ended" && S.run) {
      const r = S.run;
      const [href, words] = K.link(project, it, S.model);
      const own = [r.said ? `last line: ${r.said}` : "", r.report ? `report: ${r.report}` : "", r.log ? `log: ${r.log}` : ""].filter(Boolean);
      add(body,
        S.earlier ? h("div", { class: "small muted" }, `The last ${RUN_WORDS[it.kind]} here${r.ended ? `, ended ${fmt.datetime(r.ended)}` : ""}:`) : null,
        h("div", { class: `rn-end ${endLook(r.state)}`, attrs: { role: "status" } }, r.outcome || r.state),
        arr(r.left).length ? h("div", { class: "small" }, "Not made:", listOr(leftWords(r.left), "")) : null,
        href && (it.kind !== "still" || r.state === "done") ? h("div", {}, h("a", { class: "btn small", href }, words)) : null, // no picture, nothing to open
        toolLines(own));
    }
    if ((S.phase === "idle" || S.phase === "ended" || S.phase === "refused") && !filled() && !S.opening) {
      const prep = button(act("check", S.phase === "idle" ? "Check" : "Check Again"), { kind: "primary small", onClick: () => prepare() });
      prep.dataset.rn = "prepare";
      add(body,
        S.phase === "idle" ? h("p", { class: "small muted" }, "Check shows exactly what would run, what it costs and how long such runs took. Nothing starts until you press the button that starts it.") : null,
        h("div", { class: "row" }, prep));
      if (S.error) refusal(body, S.error);
    }
    if (S.phase === "preparing" || S.opening) add(body, h("div", { class: "muted small" }, spinner(), " Checking..."));
    if ((S.phase === "ready" || S.phase === "starting") && S.quote) {
      const q = S.quote;
      add(body, quoteView(it.kind, q));
      add(body, confirmRow());
      if (S.error) refusal(body, S.error);
    }
    clock();
    if (keepFocus) {
      const back = body.querySelector(`[data-rn="${keepFocus}"]`);
      if (back) back.focus();
    }
  }

  /** On a page with a bar: only the run that is going, how it ended and a refusal's own lines stand here. */
  function paintPage() {
    clear(body);
    if (S.phase === "idle" && !S.other && S.looked) return void prepare();
    if (S.phase === "running") {
      const since = elapsedText();
      S.elapsedEl = since ? h("span", { class: "mono" }, since) : null;
      add(body, h("div", { class: "rn-state", attrs: { role: "status" } }, spinner(), " Being made on this PC", since ? [", ", S.elapsedEl, " so far."] : ".", " You can leave this page."));
    } else if (S.run && !["done", "stopped"].includes(S.run.state) && (S.phase === "ended" || S.earlier)) { // a stop was the director's own
      const r = S.run;
      add(body, h("div", { class: `rn-end ${endLook(r.state)}`, attrs: { role: "status" } }, `${S.earlier ? "The last render" : "The render"}${r.ended ? `, ended ${fmt.datetime(r.ended)}` : ""}: ${r.outcome || r.state}`),
        toolLines([r.said ? `last line: ${r.said}` : "", r.report ? `report: ${r.report}` : "", r.log ? `log: ${r.log}` : ""].filter(Boolean)));
    }
    if (S.error) refusal(body, S.error);
    if (S.quote) add(clear(it.page.facts), quoteView(it.kind, S.quote));
    clock();
    it.page.changed();
  }

  /** Where it stands, for the bar: {phase, quote, run, earlier, other, error}. */
  const now = () => ({ phase: S.looked ? S.phase : "preparing", quote: S.quote, run: S.run, earlier: !!S.earlier, other: S.other, error: S.error, stopping: S.stopping });

  async function halt() {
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
  }

  function stopButton() {
    const b = button(act("stop", S.stopping ? "Stopping..." : "Stop"), { small: true, title: LISTS.includes(it.item) ? "Nothing more is made after this. What is made stays" : S.run && S.run.away ? "Asks for no more pictures. The one that was asked for is waited for" : "Takes this render out of ComfyUI; anything else there goes on", onClick: halt });
    b.dataset.rn = "stop";
    if (S.stopping) b.setAttribute("aria-disabled", "true");
    return b;
  }

  function confirmRow() {
    if (S.phase === "starting") return h("div", { class: "muted small", attrs: { role: "status" } }, spinner(), " Starting...");
    const open = it.kind === "still" && !S.quote.bring ? arr(S.quote.open) : []; // asked for and not answered: no other goes out before that is settled
    if (open.length) return h("div", { class: "rn-confirm" }, open.map((r) => h("div", { class: "rn-line warn" }, h("div", {}, r.said),
      r.running ? null : h("div", { class: "row" }, button(act("accept", "It Was Not Made"), { small: true, title: "Closes this request, so the picture can be asked for again. Look at the provider's own page first.", onClick: () => notMade(r.take) })))));
    const fix = it.fix ? it.fix() : null; // what mends a notice comes first, and the start stands behind it
    const first = unsaved();
    const go = button(act("start", fix ? `${K.go(S.quote)} as It Is` : K.go(S.quote)), { disabled: Boolean(first), title: first, kind: `${fix ? "run-go" : "primary run-go"}${S.quote.paid && S.quote.usd > 0 ? " pays" : ""}`, onClick: () => start() });
    go.dataset.rn = "start";
    const moved = arr(S.quote.changed);
    return h("div", { class: "rn-confirm" },
      moved.length ? h("div", { class: "rn-line warn", attrs: { role: "alert" } }, `Nothing was started, because this is not what was shown: ${moved.join("; ")}. Above is what it is now.`) : null,
      missingView([...new Set([...(it.kind === "local" ? many(S.quote.problems) : []), ...arr(S.quote.notices), ...(it.against ? it.against() : [])].map(String))]),
      fix,
      first ? h("div", { class: "rn-line warn" }, `This take has changes on Shoot that are not saved. ${first}`) : null,
      h("div", { class: "row wrap" }, go));
  }

  /** The director looked at the provider's page: that request made no picture. */
  async function notMade(take) {
    try {
      await api.stillNotMade(project, { id: it.item, take });
      S.phase = "idle";
      return prepare();
    } catch (e) {
      S.error = e;
      paint();
    }
  }

  /** `press`: the press that opened the panel, which starts it too when nothing stands first; no later press does. */
  async function prepare(press = false) {
    if (S.phase === "preparing" || S.phase === "starting" || S.phase === "running") return;
    S.phase = "preparing";
    S.error = null;
    paint();
    try {
      const quote = await K.prepare(project, it);
      if (S.phase !== "preparing") return;
      S.quote = quote;
      S.phase = "ready";
    } catch (e) {
      if (S.phase !== "preparing") return; // a part of this take was started meanwhile, from its settings
      S.quote = null;
      S.error = e;
      S.phase = "refused";
    }
    if (alive()) paint();
    if (press && S.phase === "ready" && S.quote.one_press && el.isConnected) await start(); // closed meanwhile: nothing starts
  }

  async function start() {
    if (S.phase !== "ready" || !S.quote) return;
    if (unsaved()) return paint();
    S.phase = "starting";
    S.earlier = false;
    S.error = null;
    paint();
    try {
      // the check again, against what this panel shows; a still's start does it itself, and keeps the seed that was shown
      if (it.kind !== "still") {
        S.quote = await K.prepare(project, it, S.quote.mark);
        if (S.quote.changed.length || unsaved()) {
          S.phase = "ready";
          return paint();
        }
      }
      const res = await K.start(project, S.quote, it);
      S.run = res && res.run ? res.run : null;
      S.quote = null;
      S.phase = "running";
      S.stopping = false;
      paint();
      poll();
    } catch (e) {
      S.error = e;
      S.phase = "refused"; // its check is spent: "Check again" is the way on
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
      if (!S.earlier && it.done && el.isConnected && run.state === "done" && (!run.n || run.made === run.n) && !arr(run.left).length) return void it.done(run);
    } else if (busy && S.phase !== "running") {
      S.other = `${(busy.kind || it.kind) === "still" ? "A picture is being made" : `A ${RUN_WORDS[busy.kind] || RUN_WORDS[it.kind]} is going`} ${busy.project && busy.project !== project ? `for the world ${busy.project}` : `now${busy.job ? `: ${inWords(`job:${busy.job}`)}` : busy.scene ? `: ${inWords(`scene:${busy.scene}`)}` : ""}`}; a start would be refused.`;
    }
    if (el.isConnected) paint();
    if (S.phase === "running" || busy) S.timer = setTimeout(poll, POLL_MS);
  }

  S.opening = !!it.press; // no "Check" to press meanwhile
  paint();
  // what this item's last run did, and whether a run of this kind is going now; read once on opening
  Promise.resolve().then(async () => {
    try { S.model = await api.model(project); } catch { S.model = null; }
    await poll();
    S.opening = false;
    S.looked = true;
    if (it.page && S.phase === "idle") paint();
    if (!S.other && el.isConnected && !filled() && (S.phase === "idle" || S.earlier)) prepare(!!it.press);
    else if (it.press) paint();
  });
  return { el, now, start: () => start(), prepare: () => prepare(), look: () => poll(), halt, stop: () => { clearTimeout(S.timer); clearInterval(S.tick); S.tick = 0; } };
}

/** A dialog holding one run panel. `title` defaults to the kind's own words; `it.closed()` when it closes. `it.told(run)`:
 * the run gave what was asked, so the dialog closes by itself and this says it; one that failed, was stopped or gave less stays. */
export function openRun(ctx, it) {
  const review = it.kind === "review";
  const panel = review ? reviewPanel(ctx, it) : runPanel(ctx, { ...it, done: it.told ? (run) => { m.close(); it.told(run); } : null });
  const m = modal({
    title: `${it.title || (review ? "Check with Gemini" : KIND[it.kind].title)}${it.label ? `: ${it.label}` : ""}`,
    body: panel.el,
    wide: true,
    onClose: () => { panel.stop(); if (it.closed) it.closed(); },
  });
  const first = panel.el.querySelector("[data-rn=prepare]");
  if (first) first.focus();
}

/** "Check with Gemini" for an item key (take, rung, shot, library, cast, location). */
export function reviewButton(ctx, key, label) {
  return [button(act("check_gemini"), { small: true, title: "Shows what would be sent first", onClick: () => openRun(ctx, { kind: "review", item: key, label }) })];
}
/** How the end of a run looks: a failure is red, one that was stopped or came is plain. */
export const endLook = (state) => (["done", "stopped"].includes(state) ? "" : "red");

/** The same, as a row of the item's More. file: one picture of several. */
export const reviewItem = (ctx, key, label, file) => [act("check_gemini"), () => openRun(ctx, { kind: "review", item: key, label, file })];

/** A READY entry from a turn: the button that opens that item's run panel (paid: the job on Shoot). */
export function readyButton(ctx, r) {
  const words = { review: "Check with Gemini", local: "Check this render", paid: "Check this video", voice: "Speak these lines" }[r.kind];
  if (!words || typeof r.key !== "string") return null;
  const [kind, id] = [r.key.slice(0, r.key.indexOf(":")), r.key.slice(r.key.indexOf(":") + 1)];
  const label = r.label || r.key;
  const short = kind === "job" ? titleOf(r.key) : label;
  return button(sign("run", `${words}: ${short}`), {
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
