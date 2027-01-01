// barsheet: the form of a take on Shoot: its model with that model's settings, what is attached to it, its prompt and what is
// suggested about it (views/run.js).

import { LINKS } from "./schema.js";
import { held, hold, letGo } from "./kept.js";
import { api } from "./api.js";
import { h, add, clear, button, spinner, toast, attempt, modal, errorText, openFile, patch } from "./ui.js";
import { act, byAi } from "./icons.js";
import { openJobForm, openJobAdd } from "./forms.js";
import { packagePanel } from "./panels.js";
import { versionMenu } from "./verdicts.js";
import { runPanel } from "./runs.js";
import { jobHref } from "./place.js";
import { S, afterWrite, paintBar, hrefOf, modelJob, entryOf, FORMS, formKey, showWanted } from "./shootstate.js";
import { askDraft } from "./routines.js";
import { setBar, afterSave, note } from "./bar.js";
import { redraw, props, formOf, madeBy, whoKey, links, plainHead, columns, changedUnder } from "./thing.js";
import { ref, fieldOf } from "./kinds.js";
import { ownVideo } from "./ownvideo.js";
import { loraStack, sendLoras } from "./looks.js";
import { tipsOf, dropTips } from "./tips.js";
import { lookedUp } from "./lookedup.js";
import { titleOf, numberOf, shortTitle, inWords, known, say, nameOf } from "./names.js";
import { MODELS } from "./words.js";
import { ai } from "./models.js";
import { follows, followsWords, openFollowClip } from "./followclip.js";
import { openFrames } from "./frames.js";
import { typedKey, AWAITED, arr, buildPressed, mendOf, closeRunPart, runOf } from "./views/run.js";
import { rehearsalsOf, BY_HAND, paidSection, locksView, capView, countLine } from "./takebar.js";
import { money, currentJob, finishRun, paintGoing } from "./takerun.js";

export const thread = (job) => `job:${job.id}`;
export const seconds = (x) => (typeof x === "number" ? `${Number(x.toFixed(2))} s` : "");

/** What a picture or file of the library is called. */
const pictureName = (id) => nameOf(`library:${id}`, "a picture that is gone");

/** A scene, or a shot, that no take films yet. */
export function showNoRun(sel, tests) {
  const scenes = arr(S.ctx.data && S.ctx.data.scenes);
  const scene = sel.scene ? scenes.find((s) => s.id === sel.scene) : scenes.find((s) => s.shots > 0); // in the film's order
  const name = sel.shot ? titleOf(`shot:${sel.shot}`) : scene ? titleOf(`scene:${scene.id}`) : "No scenes yet";
  const shots = scene && scene.shots;
  redraw(S.detail, ["none", name, shots, sel.shot, S.data.tests.length], () => columns(h("div", {}, plainHead(name),
    h("p", { class: "muted" }, sel.shot ? "No take films this shot yet. A take sends one prompt and its pictures to a video model, and keeps each video that comes back as a version."
      : shots ? "No takes yet. A take films some or all of the scene's shots in one go: it sends one prompt and its pictures to a video model, and keeps each video that comes back as a version."
        : "It has no shots yet, so there is nothing to film. Its shots are made on the Storyboard."), tests)));
  const open = { label: act("add_take"), onClick: () => openJobAdd(S.ctx, scene ? scene.id : null, (jid) => S && S.ctx.navigate(jobHref(S.ctx, { id: jid })), sel.shot ? [sel.shot] : undefined) };
  setBar(!shots ? { main: { label: act("open", "Go to the Storyboard"), href: hrefOf("storyboard", scene ? scene.id : null) } }
    : sel.shot ? { main: open } : { main: { label: act("write_ai", `Have ${ai()} Write a Take`), onClick: () => askDraft(S.ctx, "scenes-to-prompt", scene.id) }, others: [open] });
}

function formFor(job) {
  const key = formKey(S.project, job.id);
  if (!FORMS.has(key)) {
    const F = formOf(S.ctx, { said: "Take updated." });
    F.onChange(() => { if (S && S.pane && S.pane.F === F) formMoved(); });
    FORMS.set(key, { F, left: false });
  }
  const x = FORMS.get(key);
  x.left = false; // it is on the page again: what it holds is seen there
  return { F: x.F, key };
}

/** The model chosen in the form and not saved yet; null while it is the one the take has. */
function chosenModel(job, P) {
  const el = P.model.querySelector("select");
  return el && el.value !== String(job.target || "") ? el.value : null;
}

/** Something in the form was typed, chosen, saved or taken back. */
function formMoved() {
  const job = currentJob();
  if (!job) return;
  paintSettings(job);
  if (S.tk) paintGoing(); // its presses that start a video wait for the form too
  else paintBar();
}

/** The take in its half of the page, patched where it changed. */
export function showRun(job) {
  const runSig = JSON.stringify([runOf(job), runOf(job).kind === "local" ? job.pictures : null]); // a local render that sends other pictures is checked again
  if (S.jobKey !== job.id || S.pane.runSig !== runSig) buildJobPane(job, runSig);
  const P = S.pane;
  const rev = S.ctx.data ? S.ctx.data.rev : null;
  if (rev !== P.pkgRev) {
    P.pkgRev = rev;
    P.pkg.reload();
    if (S.tk) S.tk.facts = null; // the ledger moved: what would be sent is read again
    if (P.local && ["ready", "refused"].includes(P.local.now().phase)) P.local.prepare();
  }
  // the take's own facts moved (its model, quality or prompt changed here): the server is asked again whether and how it runs
  const jobKey = JSON.stringify([job.grade, job.run, job.prompt, job.pictures, job.settings, job.duration_s, job.guide && job.guide.name, job.takes.length]);
  if (jobKey !== P.jobFacts) {
    if (P.jobFacts !== undefined && S.tk) S.tk.facts = S.tk.quote = S.tk.refused = null;
    P.jobFacts = jobKey;
  }
  const m = modelJob(job);
  const key = thread(job);
  redraw(P.name, [known(key), job.rehearses, rehearsalsOf(job).map((j) => [j.id, j.takes.length]), job.replaces, job.history, known(`scene:${job.scene}`)], () => headView(job));
  redraw(P.basics, [known(key), job.shots, shotsOf(job).map((id) => known(`shot:${id}`)), job.made], () => props(S.ctx, key, [
    { key: "name", kind: "text", value: (known(key) || {}).own ? known(key).name : "", placeholder: (known(key) || {}).name, by: (job.made || {}).name, body: setter(job)("name") },
    { key: "shots", kind: "checks", value: job.shots, options: shotsOf(job).map((id) => [id, shortTitle(`shot:${id}`)]), by: (job.made || {}).shots, body: setter(job)("shots"), empty: "The scene has no shots" }], P.F));
  redraw(P.model, [job.target, (job.made || {}).target], () => props(S.ctx, key, [
    { key: "target", kind: "select", value: job.target, options: Object.entries(MODELS), by: (job.made || {}).target, body: setter(job)("target") }], P.F));
  paintSettings(job);
  if (P.kind === "own") {
    paintOwn(job);
    return void paintGoing();
  }
  paintPrompt(job);
  paintTips();
  redraw(P.money, [P.kind, job.cap, job.spend], () => (P.kind === "paid" ? moneyView(job, P) : null));
  redraw(P.attached, [job.target, job.pictures, m && m.refs, m && m.held, job.follows, job.frames, job.guide && job.guide.name, arr(m && m.refs).map((r) => [entryOf(r.ref), pictureName(r.ref)])], () => attachedView(job, m));
  patch(P.locks, JSON.stringify([job.locks || [], job.continuity]), () => locksView(job));
  if (P.cap) patch(P.cap, JSON.stringify([job.cap, job.spend]), () => capView(job));
  patch(P.count, JSON.stringify([job.takes.length, S.data.caps]), () => countLine(job, S.data.caps));
  paintGoing();
  showWanted();
}

/** A fold of the page; which are open holds from take to take. */
function fold(title, ...body) {
  const open = S.openFolds;
  return h("details", { class: "fold-p", open: open.has(title), on: { toggle: (e) => { if (e.target === e.currentTarget) open[e.currentTarget.open ? "add" : "delete"](title); } } },
    h("summary", {}, title), body);
}

/** The page of one take. The server's run.kind picks what makes its video: the local render, the paid one, or its reason why not. */
function buildJobPane(job, runSig) {
  const run0 = runOf(job);
  const kind = run0.why_not ? null : run0.kind; // the server's reason stands for the press whenever it gives one
  closeRunPart();
  S.jobKey = job.id;
  const { F, key } = formFor(job);
  const box = () => h("div", {});
  const P = { runSig, kind, F, formKey: key, project: S.project, jobId: job.id, clash: box(), live: box(), name: box(), basics: box(), model: box(), settings: box(), money: box(), attached: box(), locks: box(), count: box(), sends: box(), cap: null, head: box(), text: h("div", { class: "prompt-room" }) };
  P.out = h("div", { class: "fm-out" });
  P.pkg = packagePanel(S.ctx, job.id, P.out);
  P.pkgRev = S.ctx.data ? S.ctx.data.rev : null;
  S.pane = P;
  if (kind === "own") {
    P.own = ownVideo(S.ctx, job, () => finishRun());
    add(clear(S.runHost), P.name, P.basics, P.model, P.settings, P.head, P.own.el);
    add(P.live, P.earlier = box()); // paid requests from before the take was changed to this
    add(clear(S.liveHost), P.live);
    return;
  }
  buildPrompt(job, P);
  let sends = [P.sends];
  if (kind === "local") {
    P.local = runPanel(S.ctx, { kind: "local", item: job.id, page: { facts: P.sends, changed: () => S && S.pane === P && P.local && paintBar() } });
    add(P.live, P.local.el, P.stop = box());
  } else if (kind === "paid") sends = paidSection(job, P);
  if (kind !== "paid") add(P.live, P.earlier = h("div", {})); // paid requests from before the take was changed to this
  add(clear(S.liveHost), P.live);
  add(clear(S.runHost), P.name, P.basics, P.model, P.settings, P.head, P.clash, P.text, P.money, P.attached,
    kind ? fold("Exactly what is sent", sends) : null,
    fold("What must stay the same", P.locks),
    fold("Other models, and the package", P.out, P.pkg.el, P.count, h("div", { class: "row" }, button(act("settings", "Every Setting"), { small: true, onClick: () => openJobForm(S.ctx, job.id, () => (S && S.pane && S.pane.jobId === job.id ? S.pane.local : null)) }))));
  if (P.price) P.price();
}

/** What stands over the drop box of a take whose videos are the director's own files. */
function paintOwn(job) {
  redraw(S.pane.head, [job.earlier && job.earlier.length], () => h("div", {}, h("h2", {}, MODELS.own),
    h("p", { class: "muted" }, `Nothing is made here: no prompt, no settings, no cost. Drop a video in, and it is this take's next version, to watch and use like any other.${arr(job.earlier).length ? " The prompts it had are kept: choose their model again and they come back." : ""}`)));
}

const H3_SIZES = [["1344x768", "1344 x 768, wide"], ["1280x704", "1280 x 704, wide"], ["960x544", "960 x 544, wide and quicker"], ["768x1344", "768 x 1344, tall"], ["544x960", "544 x 960, tall and quicker"], ["1024x1024", "1024 x 1024, square"]];
const whole = (what) => (v) => { if (String(v).trim() === "") return ""; const n = Number(v); if (!Number.isInteger(n) || n < 0) throw new Error(`${what} is a whole number, or empty.`); return n; };

/** The version an H3 take in one part continues from; null for a chain. Its choices: nothing, the version in use of the shot just before, the rest. */
function continuesRow(job, row) {
  const c = job.continues;
  if (!c) return null;
  const named = (v) => (v === "" ? "No version chosen yet" : `${inWords(`take:${v}`)}${job.carries_on && job.carries_on.there ? "" : ", not there any more"}`);
  return row("context_from", { kind: "select", value: c.now || (c.open ? "" : "none"), show: named,
    options: [...(c.open ? [["", named("")]] : []), ["none", "Nothing"], ...arr(c.choices).map((x) => [x.take, `${inWords(`take:${x.take}`)}${x.before ? ", in use for the shot just before" : ""}`])] });
}

/** What the take's model can be set to, as rows beside its length. */
function settingRows(job, set, made) {
  const { quality, aspect, sound, h3 } = job.settings || {};
  const row = (key, more) => ({ key, by: made[key], body: set(key), ...more });
  if (h3) return [
    continuesRow(job, row),
    row("h3_size", { kind: "pick", value: h3.size, options: H3_SIZES, show: (v) => v.replace("x", " x ") }),
    h3.chain ? null : row("h3_final", { kind: "select", value: h3.final ? "1" : "0", options: [["0", "Draft, quicker"], ["1", "Final, slower"]], parse: (v) => v === "1" }),
    row("steps", { kind: "num", value: h3.steps_set ? h3.steps : "", placeholder: `${h3.steps}, the usual`, parse: whole("The number of steps") }),
    h3.chain ? null : row("h3_seed", { kind: "num", value: h3.seed, placeholder: "Another each time", parse: whole("A seed") }),
    h3.chain ? null : { key: "h3_loras", by: made.h3_loras, node: h("div", { class: "props-say" }, h3.loras.map((x) => h("div", {}, `${loraWords(x.lora)}, ${x.strength}`)),
      h("button", { type: "button", class: "linkish", dataset: { key: "loras" }, on: { click: () => openLoras(job, h3.loras) } }, h3.loras.length ? "Change Them" : "None. Add One")) },
  ];
  if (!quality) return [];
  return [
    row("quality", { kind: "select", value: quality.now, options: quality.choices }),
    row("aspect", { kind: "select", value: aspect.now, options: aspect.choices }),
    row("sound", { kind: "select", value: sound ? "1" : "0", options: [["1", "The model makes it"], ["0", "Silent"]], parse: (v) => v === "1" }),
  ];
}

export const loraWords = (path) => String(path).split("/").pop().replace(/\.safetensors$/, "");

/** The LoRAs an H3 take is made with, in order, each with its strength. They have a form of their own. */
function openLoras(job, now) {
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const stack = loraStack(() => { out.textContent = ""; }, true);
  stack.set(now.map((x) => ({ path: x.lora.replaceAll("/", "\\"), strength: String(x.strength), on: true, trigger: "" })));
  modal({ title: `LoRAs of ${titleOf(thread(job))}`, wide: true, body: [h("p", { class: "muted small" }, "They change the look or the motion of this take only. Any trigger words go in the prompt."), stack.el, out],
    actions: [{ label: act("cancel"), kind: "ghost" }, { label: act("save"), kind: "primary", onClick: async (close) => {
      const got = sendLoras(stack.get());
      if (got.error) return void (out.textContent = got.error);
      try {
        const res = await api.set(S.project, { op: "job.set", scene: job.scene, id: job.id, h3_loras: got.value.map((x) => ({ lora: x.path.replaceAll("\\", "/"), strength: x.strength })) });
        close();
        afterSave(S.ctx, res, "Saved.");
        await afterWrite(S.project);
      } catch (e) { out.textContent = errorText(e); }
    } }] });
  stack.focus();
}

/** Its number and where it stands, what it took over from, and its rehearsals. */
function headView(job) {
  const key = thread(job);
  const old = job.replaces ? `It ${job.replaces}.` : job.history;
  const played = rehearsalsOf(job).flatMap((j) => (j.takes.length ? [j.takes[j.takes.length - 1]].map((t) => ({ key: `take:${j.id}/${t.n}`, href: jobHref(S.ctx, j, t.n) })) : [{ key: `job:${j.id}`, href: jobHref(S.ctx, j) }]));
  const rehearsed = job.rehearses && known(`job:${job.rehearses}`);
  return h("div", {}, plainHead(numberOf(key), key),
    old ? h("p", { class: "muted small" }, say(old, job.scene)) : null,
    rehearsed || played.length ? links(rehearsed ? [LINKS.job.job, [ref(`job:${job.rehearses}`, jobHref(S.ctx, { id: job.rehearses }))]] : null,
      played.length ? [LINKS.job.take, played.map((x) => ref(x.key, x.href))] : null) : null);
}

/** The op that sets one property of the take. */
const setter = (job) => (k) => (v) => ({ op: "job.set", scene: job.scene, id: job.id, [k]: v });
/** The shots of its scene, in their order. */
const shotsOf = (job) => arr((arr(S.model && S.model.scenes).find((x) => x.sid === job.scene) || {}).shots).map((x) => x.id).sort((a, b) => (known(`shot:${a}`) || {}).n - (known(`shot:${b}`) || {}).n);

/** What belongs to the model it has: its settings and the length. Another one chosen and not saved has its own, so these go. */
function paintSettings(job) {
  const P = S.pane;
  const next = chosenModel(job, P);
  const byHand = Boolean((modelJob(job) || {}).sends_hand);
  redraw(P.settings, [next !== null, byHand, job.target, job.settings, job.duration_s, job.made, job.guide && [job.guide.name, job.guide.exists], job.follows, job.carries_on, job.continues, arr(job.continues && job.continues.choices).map((x) => inWords(`take:${x.take}`))], () => {
    if (next !== null) return h("p", { class: "muted small tk-next", attrs: { role: "status" } }, `Its own prompt and settings show after ${act("update_take").words}.`);
    const made = job.made || {};
    const set = setter(job);
    return h("div", { class: "tk-settings" }, byHand ? h("p", { class: "small" }, BY_HAND) : null, props(S.ctx, thread(job), [
      { key: "duration", kind: "text", value: seconds(job.duration_s), by: made.duration_s, made: "duration_s", body: set("duration"),
        parse: (v) => { const n = Number(String(v).replace(/\s*s$/i, "").replace(",", ".")); if (!(n > 0)) throw new Error("The length is a number of seconds above 0."); return n; } },
      ...settingRows(job, set, made),
      job.guide && job.target !== "own" ? { key: "guide", node: h("div", { class: "props-say" }, h("button", { type: "button", class: "linkish", on: { click: () => openFile(job.guide, S.project) } }, followsWords(job.follows) || job.guide.name), job.guide.exists ? null : " (not on disk)") } : null,
    ], P.F), whoKey(Object.values(made).includes("ai")));
  });
}

/** What a paid take may cost, and what it has cost. */
function moneyView(job, P) {
  const { project } = P;
  const spent = job.spend ? job.spend.usd : 0;
  return props(S.ctx, thread(job), [
    { key: "budget", kind: "num", value: job.cap ? job.cap.usd : "",
      parse: (v) => { const n = Math.round(Number(String(v).replace(/^\$/, "").replace(",", ".")) * 100) / 100; if (!(n > 0)) throw new Error("The budget is a number of dollars above 0."); return n; },
      send: async (usd) => {
        const res = await api.takeCap(project, { job: job.id, usd });
        if (S && S.tk && S.tk.jobId === job.id) S.tk.refused = null; // a refusal at the budget was about the old one
        return res;
      } },
    { key: "spent", label: "Spent", node: h("div", { class: "props-say" }, `${money(spent)}${job.spend && job.spend.unpriced ? `, ${job.spend.unpriced} not priced` : ""}`) }], P.F);
}

export const ROLE_WORDS = { look: "for the look", prop: "a prop", first: "first picture", last: "last picture", anchor: "at a moment", panel: "a panel", guide: "guide video", framing: "framing and poses", voice: "voice", music: "music", sound: "sound" };

/** What the frames dialog reads of its own take, whichever is on the page by then; null once the page has it no more. */
const framesRead = (project, id) => () => {
  const job = S && S.project === project && arr(S.data && S.data.jobs).find((j) => j.id === id);
  return job ? { job, refs: arr((modelJob(job) || {}).refs), entry: entryOf, roles: ROLE_WORDS } : null;
};

/** What the take sends, in its order, each with the number its prompt calls it by, the press that puts another in its place, the
    one that takes it off, and under them the one that attaches one more. Both act at once. heldAt: the seconds at which H3 is given
    a line's recording to say. */
function attachedView(job, m) {
  const refs = arr(m && m.refs);
  const heldAt = (m && m.held) || {};
  const people = [...new Set(refs.flatMap((r) => { const e = entryOf(r.ref); return [...arr(e && e.cast).map((n) => `cast:${n}`), ...arr(e && e.locations).map((n) => `place:${n}`), ...arr(e && e.props).map((n) => `prop:${n}`)]; }))];
  const drop = (r) => async (e) => {
    e.currentTarget.disabled = true;
    const res = await attempt(() => api.set(S.project, { op: "job.ref.remove", scene: job.scene, id: job.id, ref: r.ref, role: r.role }));
    if (res) afterSave(S.ctx, res, "Removed from this take. It stays in Assets.");
    if (S) await afterWrite(S.project);
  };
  const count = { video: job.guide && !job.follows ? 1 : 0 }; // its blockout goes before them
  const unsent = arr(job.pictures && job.pictures.unsent).length;
  const mend = unsent ? mendOf(job) : null;
  const framed = job.frames && (((S.model && S.model.vocab && S.model.vocab.target_roles) || {})[job.target] || []).includes("framing");
  return h("div", {}, h("h2", { title: fieldOf("job", "refs").help }, "Attached"),
    refs.length ? h("ol", { class: "tk-refs" }, refs.map((r) => {
      const e = entryOf(r.ref);
      const f = e && e.file;
      const name = pictureName(r.ref);
      const held = arr(heldAt[r.ref]);
      const sort = f && KIND_WORDS[f.kind] && !held.length ? f.kind : null;
      count[sort] = (count[sort] || 0) + 1;
      const called = held.length ? `Heard at ${held.map((x) => seconds(x)).join(" and ")}:` : sort ? `${sort === "image" && job.target === "h3" ? "Picture" : KIND_WORDS[sort]} ${count[sort]}` : "";
      return h("li", {},
        f && f.exists && f.kind === "image" ? h("button", { type: "button", class: "tk-thumb", title: `${name}: look at it, or send another in its place`, on: { click: () => openSent(job, r, called) } }, h("img", { src: f.url, alt: name, loading: "lazy" }))
          : f && f.exists && f.kind === "audio" ? h("audio", { src: f.url, controls: true, preload: "none", attrs: { "aria-label": name } })
            : f && f.exists ? h("button", { type: "button", class: "linkish", on: { click: () => openFile(f, S.project) } }, act("open").words) : h("span", { class: "faint small" }, "not on disk"),
        h("div", { class: "tk-ref" }, called ? h("b", {}, called) : null, h("span", {}, name, ROLE_WORDS[r.role] ? h("span", { class: "faint" }, `, ${ROLE_WORDS[r.role]}`) : null)),
        button(act("detach"), { small: true, kind: "ghost", title: `Do not send ${name}. It stays in Assets.`, onClick: drop(r) }));
    })) : h("p", { class: "muted" }, "Nothing is attached: only the words are sent."),
    unsent ? h("p", { class: "small muted" }, `${unsent === 1 ? "One thing its shots have is" : `${unsent} things its shots have are`} not attached.`) : null,
    h("div", { class: "row wrap" }, button(act("attach"), { small: true, onClick: () => addPicture(job, refs) }),
      follows(S.model, job.target) ? button(act("follow_clip"), { small: true, title: "The take moves as a clip does: its depth, its skeleton, its motion or the clip itself", onClick: () => openFollowClip(S.ctx, { job: { ...job, refs }, model: S.model, onDone: () => S && afterWrite(S.project) }) }) : null,
      framed ? button(act("frames_from_clip"), { small: true, title: "A frame of the clip each shot came from gives this take the shot's framing and poses", onClick: () => openFrames(S.ctx, { job, read: framesRead(S.project, job.id), onDone: (project) => afterWrite(project) }) }) : null,
      mend ? button(mend.label, { small: true, kind: "ghost", onClick: mend.onClick }) : null),
    people.length ? links([LINKS.job.cast, people.map((k) => ref(k.replace(/^place:/, "location:"), hrefOf("assets", k)))]) : null);
}
const KIND_WORDS = { image: "Image", video: "Video", audio: "Audio" };

/** One picture the take sends, large, and the others there are of the same person or place: one press puts another in its place, so
    the prompt's number for it stays. */
function openSent(job, r, called) {
  const e = entryOf(r.ref);
  const lib = arr(S.model && S.model.library);
  const same = (x) => x.id !== e.id && x.kind === "image" && !x.to_make && x.file && x.file.exists && (arr(x.cast).some((n) => arr(e.cast).includes(n)) || arr(x.locations).some((n) => arr(e.locations).includes(n)) || arr(x.props).some((n) => arr(e.props).includes(n)));
  const inUse = new Set([...arr(S.model.cast).map((c) => c.sheet), ...arr(S.model.locations).map((l) => l.plate), ...arr(S.model.props).map((p) => p.picture)].map((f) => (f && f.path) || f).filter(Boolean));
  const others = lib.filter(same).sort((a, b) => inUse.has(b.path) - inUse.has(a.path));
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const m = modal({ title: `${called}: ${pictureName(e.id)}`, wide: true, body: [h("img", { class: "pic-big", src: e.file.url, alt: pictureName(e.id) }),
    others.length ? [h("h3", {}, "Send another in its place"), h("div", { class: "sent choose" }, others.map((x) => h("button", { type: "button", class: "sent-pick", on: { click: async () => {
      try {
        const res = await api.set(S.project, { op: "job.ref.set", scene: job.scene, id: job.id, ref: e.id, role: r.role, by: x.id });
        m.close();
        afterSave(S.ctx, res, `Saved. ${called} is another picture now.`);
      } catch (err) {
        out.textContent = errorText(err);
        return;
      }
      if (S) await afterWrite(S.project);
    } } }, h("img", { src: x.file.url, alt: "", loading: "lazy" }), h("span", {}, pictureName(x.id), inUse.has(x.path) ? h("span", { class: "faint" }, ", in use now") : null))))] : h("p", { class: "muted" }, "There is no other picture of it."), out],
  actions: [{ label: act("open", "Open It on Assets"), onClick: (close) => { close(); S.ctx.navigate(hrefOf("assets", `library:${e.id}`)); } }, { label: act("cancel", "Close"), kind: "ghost" }] });
}

/** Choose what else the take sends, by its picture. */
function addPicture(job, refs) {
  const there = new Set(refs.map((r) => r.ref));
  const roles = ((S.model && S.model.vocab && S.model.vocab.target_roles) || {})[job.target] || [];
  const roleOf = (e) => e.frame && roles.includes("framing") ? "framing" : arr(e.tags).map((t) => (t === "style" ? "look" : t)).find((t) => roles.includes(t)) || (arr(e.cast).length ? "character" : arr(e.locations).length ? "location" : e.kind === "audio" ? "sound" : e.kind === "video" ? "guide" : "prop");
  const all = arr(S.model && S.model.library).filter((e) => e.kind !== "model" && !there.has(e.id) && e.file && e.file.exists && roles.includes(roleOf(e)));
  const out = h("div", { class: "hint red", attrs: { role: "alert" } });
  const m = modal({ title: `${act("attach").words} a picture or a file`, wide: true, body: [
    all.length ? h("div", { class: "sent choose" }, all.map((e) => h("button", { type: "button", class: "sent-pick", on: { click: async () => {
      try {
        const res = await api.set(S.project, { op: "job.ref.add", scene: job.scene, id: job.id, ref: e.id, role: roleOf(e) });
        m.close();
        afterSave(S.ctx, res, `Attached: ${pictureName(e.id)}.`);
      } catch (err) {
        out.textContent = errorText(err);
        return;
      }
      if (S) await afterWrite(S.project);
    } } }, e.file.kind === "image" ? h("img", { src: e.file.url, alt: "", loading: "lazy" }) : h("div", { class: "sent-file" }, e.file.kind), h("span", {}, pictureName(e.id)))))
      : h("p", { class: "muted" }, "Every picture this model can take is sent already. New ones are made or added on Assets."), out],
  actions: [{ label: act("open", "Go to Assets"), onClick: (close) => { close(); S.ctx.navigate(hrefOf("assets")); } }, { label: act("cancel", "Close"), kind: "ghost" }] });
}

function buildPrompt(job, P) {
  P.boxKey = typedKey(job); // whose words stand in the box
  P.area = h("textarea", { class: "prompt-box", placeholder: `No prompt yet for this model. Write it here, or press ${act("build_prompt").words}: ${ai()} writes it from the scene, its beats and its shots.`, dataset: { kept: "", key: `prompt:${job.id}` }, attrs: { "aria-label": "Prompt" } });
  P.area.readOnly = Boolean(job.prompt && job.prompt.v); // until the one in use is read: nothing is typed over words that were not seen
  P.over = P.area.defaultValue = ""; // the saved prompt that the words in the box were typed over
  P.area.addEventListener("input", () => {
    if (typed(P)) keepWords(P, P.over);
    else { P.over = P.area.defaultValue; dropWords(P); }
    paintClash(P);
    P.F.changed();
  });
  P.area.addEventListener("keydown", (e) => { if (e.key === "s" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); updateTake(); } });
  P.changes = h("div", { hidden: true });
  P.tips = h("div", { class: "tips", hidden: true, attrs: { "aria-live": "polite" } });
  add(P.text, P.tips, P.changes, P.area);
  const { label } = fieldOf("job", "prompt");
  P.unjoin = P.F.add({ label, dirty: () => typed(P), clash: () => clashes(P), save: () => savePrompt(P), reset: () => { takeSaved(P); if (S && S.pane === P) paintTips(); },
    refuse: (why) => { if (typed(P)) keepWords(P, P.over, why); paintClash(P); return P.clash.isConnected; },
    first: () => { const now = arr(S && S.data && S.data.jobs).find((j) => j.id === P.jobId); return Boolean(now && S.pane === P && chosenModel(now, P) !== null); }, // the words are of the model it still has
    fields: () => (P.area.readOnly ? [] : [{ key: "prompt", label, value: P.area.value, saved: P.area.defaultValue, changed: typed(P) }]) });
}

export const typed = (P) => P.area.value !== P.area.defaultValue && Boolean(P.area.value.trim() || P.area.defaultValue.trim());
/** Whether the prompt in use became another one after the director typed in the box. */
const clashes = (P) => typed(P) && P.over !== P.area.defaultValue;
/** The words of the box are kept, with the saved prompt they were typed over; null: over what comes of the save that is on its way. why: they
    were refused. */
function keepWords(P, over, why = "") {
  P.F.drafts.set(P.boxKey, { value: P.area.value, over, why });
  hold(P.boxKey, { text: P.area.value, over });
}
function dropWords(P, key = P.boxKey) {
  P.F.drafts.delete(key);
  letGo(key);
}
function takeSaved(P) {
  P.area.value = P.over = P.area.defaultValue;
  dropWords(P);
  paintClash(P);
}
function paintClash(P) {
  clear(P.clash);
  const { why } = P.F.drafts.get(P.boxKey) || {};
  if (why) add(P.clash, h("p", { class: "hint red", attrs: { role: "alert" } }, why));
  if (clashes(P)) add(P.clash, h("p", { class: "small", attrs: { role: "status" } }, changedUnder(P.area.defaultValue.trim(), true, () => { takeSaved(P); paintTips(); P.F.changed(); },
    () => { P.over = P.area.defaultValue; keepWords(P, P.over); paintClash(P); P.F.changed(); })));
}

/** The prompt in use, read again when it is another version; words being typed stay in the box. P.reading: until it is there. */
function paintPrompt(job) {
  const P = S.pane;
  const mine = readPrompt(job, P);
  if (!mine) return;
  P.reading = mine;
  mine.finally(() => { if (P.reading === mine) P.reading = null; });
}
function readPrompt(job, P) {
  const p = job.prompt;
  const key = typedKey(job);
  const sig = JSON.stringify([job.target, p && [p.v, p.mark, p.file && p.file.bytes, arr(p.versions).length], job.made && job.made.prompt]);
  return P.promptSig === sig ? null : showPrompt(job, P, sig, key);
}
async function showPrompt(job, P, sig, key) {
  const p = job.prompt;
  const before = P.promptV;
  P.promptSig = sig;
  P.promptV = p ? p.v : null;
  const vs = arr(p && p.versions).map((x) => x.v);
  const older = p ? arr(p.versions).slice(vs.indexOf(p.v) + 1) : [];
  const prev = (older.find((x) => !x.for || x.for === job.target) || {}).v || null; // another model's prompt is another text
  const many = vs.length > 1;
  add(clear(P.head), h("div", { class: "row wrap prompt-head" }, h("h2", {}, fieldOf("job", "prompt").label),
    p ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, p, promptMoved)
      : arr(job.earlier).length ? versionMenu(S.project, { scope: job.id, kind: "prompt", text: true, what: `the prompt of ${titleOf(thread(job))}` }, { v: null, versions: job.earlier }, promptMoved) : null,
    prev ? P.look = button(act("compare", "What Changed"), { small: true, kind: "ghost", title: `Against ${prev}, the version before it`, onClick: () => showChanges(job, prev, P.changes.hidden) }) : null,
    P.build = button(byAi(act("build_prompt")), { small: true, kind: "ghost", title: `${ai()} writes this model's prompt from the scene, its beats, its shots and what is attached, as a new version. The one before it is kept.`, onClick: () => buildPressed(currentJob()) }),
    P.look2 = button(byAi(act("check", "Review My Prompt")), { small: true, kind: "ghost", title: `${ai()} reads it against the model's guide and your shots, and suggests changes. You apply the ones you want.`, onClick: () => reviewPrompt(currentJob()) }),
    madeBy(S.ctx, thread(job), "prompt", (job.made || {}).prompt)), p ? lookedUp(p.looked_up) : null);
  P.changes.hidden = true;
  P.area.hidden = false;
  let text = "";
  if (p && p.file && p.file.text_url) {
    try {
      text = (await api.text(p.file.text_url)).text || "";
    } catch (e) {
      toast(errorText(e), "error");
    }
  }
  if (!S || S.pane !== P || P.promptSig !== sig) return;
  if (P.boxKey !== key) P.F.drafts.delete(P.boxKey); // another model's words wait in this browser for that model
  P.boxKey = key;
  P.area.defaultValue = text;
  P.area.readOnly = false;
  const kept = held(key);
  const left = P.F.drafts.get(key) || (kept && (typeof kept === "string" ? { value: kept, over: null } : { value: kept.text, over: kept.over }));
  const words = left ? left.value : text;
  if (P.area.value !== words) P.area.value = words; // the same words set again would move the cursor
  P.over = left && typeof left.over === "string" ? left.over : text;
  if (typed(P)) keepWords(P, P.over, left && left.why); else { P.over = text; dropWords(P); }
  paintClash(P);
  P.F.changed();
  const mine = `${S.project}\n${job.id}`; // as awaitRewrite keeps it: whatever model it is for
  const asked = AWAITED.get(mine);
  if (p && asked !== undefined && asked !== p.v) {
    AWAITED.delete(mine);
    note(typed(P) ? `${ai()} wrote the prompt again. Yours still stands in the box: choose there.` : many ? `${ai()} rewrote the prompt. What it changed is marked.` : `${ai()} wrote the prompt.`);
    if (asked && vs.includes(asked)) showChanges(job, asked, true);
  } else if (before && p && before !== p.v && !P.saved) note(`The prompt is ${p.v} now.`);
  P.saved = false;
}

/** The words that differ from an earlier version, marked in the text; the same press goes back to the box. */
async function showChanges(job, prev, on) {
  const P = S.pane;
  const label = (x) => { if (P.look) P.look.textContent = x; };
  if (!on || typed(P)) {
    P.changes.hidden = true;
    P.area.hidden = false;
    label("What changed");
    return;
  }
  let d;
  try {
    d = await api.compare(S.project, { scope: job.id, kind: "prompt", a: prev, b: job.prompt.v });
  } catch (e) {
    return void toast(errorText(e), "error");
  }
  if (!S || S.pane !== P) return;
  const words = (side, tag, cls) => side.text.map(([w, marked]) => (marked ? h(tag, { class: cls }, w) : w));
  const n = d.rows.filter((r) => r.is !== "same").length;
  add(clear(P.changes), h("p", { class: "small muted" }, n ? `${n} ${n === 1 ? "line differs" : "lines differ"} from ${prev}. Press Back to the prompt to change it.` : `It says the same as ${prev}.`),
    h("div", { class: "prompt-diff" }, d.rows.map((r) => (r.is === "same" ? h("p", { class: "same" }, r.b.text.map(([w]) => w))
      : [r.a && r.is !== "added" ? h("p", { class: "was" }, r.is === "removed" ? h("del", { class: "old" }, r.a.text.map(([w]) => w)) : words(r.a, "del", "old")) : null,
        r.b && r.is !== "removed" ? h("p", {}, r.is === "added" ? h("ins", { class: "new" }, r.b.text.map(([w]) => w)) : words(r.b, "ins", "new")) : null]))));
  P.changes.hidden = false;
  P.area.hidden = true;
  label("Back to the prompt");
}

/** The words in the box become the prompt in use; an emptied box takes the prompt out of use, and the old one stays among its
    versions. Part of the form of `P`, the page of one take: it is that take's prompt whatever the page shows by then, and a refusal is
    thrown to the form. -> the server's answer. */
async function savePrompt(P) {
  if (P.reading) {
    await P.reading;
    if (clashes(P)) throw new Error("It was changed while you were typing. Choose at the prompt: yours, or the saved one.");
  }
  const key = P.boxKey;
  const text = P.area.value;
  const none = !text.trim();
  const res = await api.set(P.project, none ? { op: "prompt.clear", id: P.jobId, v: P.promptV } : { op: "text.new", scope: P.jobId, kind: "prompt", text });
  const left = P.F.drafts.get(key); // typed on in the meantime, here or on the same take opened again
  if (left && left.value !== text) {
    P.F.drafts.set(key, { value: left.value, over: null });
    hold(key, { text: left.value, over: null });
  } else dropWords(P, key);
  P.area.defaultValue = P.over = none ? "" : text;
  if (none && P.area.value === text) P.area.value = "";
  P.saved = true;
  if (none) dropTips(P.project, P.jobId);
  if (S && S.tk && S.pane === P) S.tk.refused = S.tk.facts = null;
  return res.change && !res.change.n && await staysOnRecord(P) ? { ...res, no_undo: "a video of this take may already have used the prompt" } : res;
}

/** Whether the last change of the take stays because of a run: a save with no number may also be one that another save came in between. */
async function staysOnRecord(P) {
  const { changes } = await api.activity(P.project, `job:${P.jobId}`).catch(() => ({}));
  return Boolean(arr(changes)[0] && changes[0].stays);
}

/** Update Take: everything changed in the form, saved. */
export async function updateTake() {
  const { F, formKey: key } = S.pane;
  if (F.busy() || !F.dirty()) return;
  const done = await F.save();
  const x = FORMS.get(key);
  if (done && x && x.F === F) x.left = false; // its page may have been left meanwhile
}

/** Cancel: everything in the form as it is saved. */
export function cancelTake() {
  const { F } = S.pane;
  F.cancel();
  if (F.dirty()) F.cancel(); // the settings of its own model came back with what was typed in them
}
export const formDirty = () => !!S.pane && S.pane.F.dirty();
/** What of the form waits for a choice between two values, and whether something else is left to save. */
export const formStands = () => (S.pane ? { clash: S.pane.F.clashes(), ready: S.pane.F.ready() } : {});
export const formBusy = () => !!S.pane && S.pane.F.busy();

export function reviewPrompt(job) {
  const text = S.pane.area.value;
  if (!text.trim()) return void toast("Write the prompt first.", "error");
  const said = S.ctx.reviewPrompt({ job: job.id, text, label: titleOf(thread(job)) });
  if (said) toast(said, "info");
}

/** Each suggestion beside the prompt: why, the words it changes, and the press that puts them in the box. */
export function paintTips() {
  const P = S && S.pane;
  const job = S && currentJob();
  if (!P || !P.tips || !job) return;
  const t = tipsOf(S.project, job.id);
  P.tips.hidden = !t;
  clear(P.tips);
  if (!t) return;
  t.target = t.target || job.target;
  if (t.target !== job.target) return void dropTips(S.project, job.id); // they were for another model's prompt
  for (const x of t.rows) if (x.done && P.area.value.includes(x.old) && !(x.new && P.area.value.includes(x.new))) x.done = false; // taken back
  const shut = button(act("cancel", "Close"), { small: true, kind: "ghost", onClick: () => dropTips(S.project, job.id) });
  if (t.going) return void add(P.tips, h("div", { class: "tips-head" }, h("span", { class: "muted" }, spinner(), ` ${ai()} is reading your prompt. You can go on typing.`), shut));
  const open = t.rows.filter((x) => !x.done);
  const apply = (rows) => {
    const at = P.area.value;
    let text = at;
    for (const x of rows) {
      if (!text.includes(x.old)) { x.gone = true; continue; }
      text = text.replace(x.old, () => x.new);
      x.done = true;
    }
    if (text !== at) {
      if (!P.area.hidden) P.area.focus();
      P.area.value = text;
      P.area.dispatchEvent(new Event("input"));
    }
    paintTips();
  };
  add(P.tips, h("div", { class: "tips-head" }, h("b", {}, t.rows.length ? `${t.rows.length} ${t.rows.length === 1 ? "suggestion" : "suggestions"}` : "Nothing to change. The chat says how it stands."),
    open.length > 1 ? button(act("accept", `Apply All ${open.length}`), { small: true, onClick: () => apply(open) }) : null, shut),
  t.rows.length ? h("ol", {}, t.rows.map((x) => h("li", { class: x.done ? "done" : "" }, h("div", { class: "tip" }, h("div", {}, h("p", {}, x.why),
    x.done ? null : h("p", { class: "tip-words" }, h("del", { class: "old" }, x.old), " ", x.new ? h("ins", { class: "new" }, x.new) : null),
    x.gone && !x.done ? h("p", { class: "small warn" }, "The prompt does not have these words any more.") : null),
  x.done ? h("span", { class: "small muted" }, "In the prompt") : button(act("accept", "Apply"), { small: true, onClick: () => apply([x]) }))))) : null);
}

/** After another version of the prompt came into use. */
export async function promptMoved() {
  if (!S) return; // the director left the page while the answer was on its way
  if (S.tk) { S.tk.refused = null; S.tk.facts = null; }
  await afterWrite(S.project);
}
