// barsheet: a 3D scene laid out from a clip, one dialog opened from the 3D Blockout page. A video of the library is cut into its shots, whose
// times the director can set; Gemini reads it as a rough set with cameras (the ordinary review panel: its press is what uploads), or Claude
// reads the stills of it in a conversation; then the director says which shot goes where and who is who, and Lay Out puts it into the scene
// as one change. Every shot comes with how closely its cameras and people match its pictures. The shots of the scene keep their lengths.

import { act, byAi } from "./icons.js";
import { api } from "./api.js";
import { h, add, clear, fmt, button, errorText, lightbox, modal, spinner, toast } from "./ui.js";
import { nameOf, titleOf } from "./names.js";
import { afterSave } from "./bar.js";
import { clipPick } from "./clippick.js";
import { reviewPanel } from "./reviewpanel.js";
import { sceneBlock } from "./work.js";
import { ai } from "./models.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const LOOK_MS = 3000;
const secs = (x) => String(Math.round(x * 100) / 100);
const shotName = (id) => [id, nameOf(`shot:${id}`)].filter((x, i, all) => x && all.indexOf(x) === i).join(", ");

/** The times as they are typed: numbers with commas or spaces between them, or null. */
export function timesIn(text) {
  const parts = String(text).trim().split(/[\s,;]+/).filter(Boolean);
  const out = parts.map((x) => (/^\d+(\.\d+)?$/.test(x) ? Number(x) : NaN));
  return out.length && out.every(Number.isFinite) ? out : null;
}

/** Which shot of the scene each shot of the clip goes to before the director says so: one after the other. */
export const inOrder = (read, shots) => Object.fromEntries(arr(read).map((s, i) => [String(s.n), (shots[i] || {}).id || ""]));

/** openClipLayout(ctx, {scene, laid, clip, onDone}). laid: the clip that was laid out here last; clip: the video its shots came from (app_blockout.py blockout3d_open). */
export async function openClipLayout(ctx, { scene, laid = null, clip = null, onDone }) {
  const { project } = ctx;
  const S = { it: null, busy: "", error: "", panel: null, shown: "", onto: {}, who: {}, typed: null, seq: 0, laying: false };
  const before = h("div", {}), shots = h("div", {}), read = h("div", {}), where = h("div", {});
  const third = h("div", { hidden: true }, h("div", { class: "fm-sub" }, "3. Read as a set with cameras"), read);
  const fourth = h("div", { hidden: true }, h("div", { class: "fm-sub" }, "4. What goes where"), where);
  const pick = clipPick(ctx, { id: (laid && laid.clip) || clip, onPick: () => look(null, true) });
  const go = button(act("lay_out"), { kind: "primary", disabled: true, onClick: lay });

  function stopPanel() { if (S.panel) S.panel.stop(); S.panel = null; }

  /** The chosen clip as the desk has it. cuts: other times for its shots. fresh: what is on screen of another clip goes. */
  async function look(cuts = null, fresh = false) {
    const id = pick.id(), seq = ++S.seq;
    S.typed = cuts && cuts.join(", ");
    if (fresh) { S.it = null; S.shown = ""; S.onto = {}; S.who = {}; }
    S.error = "";
    if (!id) { stopPanel(); return paint(); }
    if (fresh || cuts) { S.busy = cuts ? "Cutting it at these times..." : "Finding its shots..."; paint(); }
    try {
      const it = await api.blockout3dClip(project, scene, id, cuts, fresh);
      if (seq !== S.seq || !m.el.isConnected) return;
      const again = !S.it || !it.read || !S.it.read || S.it.read.id !== it.read.id;
      S.it = it;
      S.typed = null;
      if (it.read && again) { S.onto = Object.keys(it.onto).length ? { ...it.onto } : inOrder(it.read.shots, it.shots); S.who = {}; }
    } catch (e) {
      if (seq !== S.seq || !m.el.isConnected) return;
      S.error = errorText(e);
    }
    S.busy = "";
    paint();
  }

  function paint() {
    const { it } = S, id = pick.id();
    go.disabled = S.laying || !it || !it.read || !Object.values(S.onto).some(Boolean);
    go.title = !it || !it.read ? "The clip is read first." : go.disabled && !S.laying ? "Choose a shot of the scene first." : "The set, the people and the cameras go into the scene, as one change";
    const now = JSON.stringify([id, S.busy, S.error, it && [it.bounds, it.why, it.read && it.read.id, it.stills[0][0].url, it.shots]]);
    if (now === S.shown) return;
    S.shown = now;
    clear(shots); clear(read); clear(where);
    stopPanel();
    third.hidden = !it || !!S.busy;
    fourth.hidden = third.hidden || !it.read;
    if (!id) return void add(shots, h("p", { class: "small muted" }, "Choose the clip first."));
    if (S.busy) return void add(shots, h("p", { class: "small muted", attrs: { role: "status" } }, spinner(), " ", S.busy));
    if (S.error) add(shots, h("div", { class: "hint red", attrs: { role: "alert" } }, S.error));
    if (!it) return;
    paintShots(it);
    if (it.read) paintRead(it);
    else {
      if (it.why) add(read, h("p", { class: "small warn", attrs: { role: "status" } }, it.why));
      paintReaders(it);
    }
  }

  function paintShots(it) {
    const all = it.stills.flat();
    const box = h("input", { class: "input", type: "text", value: S.typed ?? it.bounds.map(secs).join(", "), attrs: { "aria-label": "Where its shots begin, and where the last one ends, in seconds", spellcheck: "false", "data-asks": "" },
      on: { keydown: (e) => { if (e.key === "Enter") { e.preventDefault(); use(); } } } });
    const use = () => {
      const t = timesIn(box.value);
      if (!t) return void toast("Write the times in seconds, one after the other: 0, 2.4, 5.1.", "error");
      look(t);
    };
    add(shots, h("div", { class: "cl-shots" }, it.stills.map((row, i) => h("figure", { class: "cl-shot" },
      h("div", { class: "cl-pair" }, row.map((f, k) => h("button", { type: "button", class: "cl-still", attrs: { "aria-label": `Shot ${i + 1}, picture ${k + 1} of ${row.length}` }, on: { click: () => lightbox(all, all.indexOf(f)) } }, h("img", { src: f.url, alt: "", loading: "lazy" })))),
      h("figcaption", { class: "small" }, `Shot ${i + 1}: `, h("span", { class: "muted" }, `${secs(it.bounds[i])} to ${secs(it.bounds[i + 1])} s`))))),
    h("label", { class: "cl-times" }, h("span", { class: "small muted" }, `Where its shots begin and the last one ends, in seconds. At most ${it.most} shots are read at once; the clip is ${secs(it.length)} s long.`),
      h("div", { class: "row" }, box, button(act("use_times"), { small: true, onClick: use }))));
  }

  /** Gemini on the director's press, or Claude in the conversation of this page. */
  function paintReaders(it) {
    S.panel = reviewPanel(ctx, { item: `library:${it.clip}`, brief: "layout", label: `the clip ${it.clip}` });
    add(read, h("p", { class: "small muted" }, "Gemini measures every person in every picture and tells the beat of each shot. That takes about ten minutes."), S.panel.el, h("div", { class: "row wrap cl-else" },
      button(byAi(act("read_stills", `Have ${ai()} Read the Stills`)), { small: true, onClick: byClaude }),
      h("span", { class: "small muted" }, `${ai()} measures the same stills in the conversation but does not see the clip move, and lays it out by itself: shot 1 goes to the first shot of the scene, and so on.`)));
  }

  function byClaude() {
    const { clip } = S.it;
    m.close();
    ctx.discuss(`scene:${scene}`, titleOf(`scene:${scene}`), { mode: "do", text: `Lay this 3D scene out from the clip ${clip}: read its stills with the scene3d tool, clip ${clip}.`, send: true });
  }

  function paintRead(it) {
    const r = it.read;
    add(read, h("p", {}, `Gemini read it${r.date ? `, ${fmt.datetime(r.date)}` : ""}: ${r.things} ${r.things === 1 ? "thing" : "things"} in ${r.places === 1 ? "one place" : `${r.places} places`}, ${r.figures.length} ${r.figures.length === 1 ? "person" : "people"}.`),
      it.why ? h("p", { class: "small warn", attrs: { role: "status" } }, `This is an earlier reading. Of the last one: ${it.why}`) : null,
      r.same ? null : h("p", { class: "small warn" }, "The times of its shots were changed since. What is laid out is what Gemini read, by the times below."),
      r.left.length ? h("details", { class: "rn-tool" }, h("summary", {}, `Left out: ${r.left.length}`), h("ul", { class: "small" }, r.left.map((x) => h("li", {}, x)))) : null,
      h("div", { class: "row" }, button(act("refresh", "Have It Read Again"), { small: true, onClick: (e) => { e.currentTarget.closest(".row").remove(); paintReaders(it); } })));
    const choose = (value, options, label, put) => {
      const el = h("select", { class: "select", attrs: { "aria-label": label }, on: { change: () => { put(el.value); paint(); } } }, options.map(([v, w]) => h("option", { value: v }, w)));
      el.value = value;
      return el;
    };
    add(where, h("div", { class: "cl-rows" }, r.shots.map((s) => {
      const el = choose(S.onto[s.n] || "", [["", "Not used"], ...it.shots.map((x) => [x.id, `${shotName(x.id)} (${secs(x.length)} s)`])], `Where shot ${s.n} of the clip goes`, (v) => {
        for (const k of Object.keys(S.onto)) if (v && S.onto[k] === v) S.onto[k] = ""; // a shot of the scene gets one of the clip
        S.onto[s.n] = v;
        for (const [k, x] of Object.entries(boxes)) x.value = S.onto[k] || "";
      });
      boxes[s.n] = el;
      return h("div", { class: "cl-row" }, h("div", {}, h("b", {}, `Shot ${s.n}`), h("span", { class: "muted" }, ` ${secs(s.from)} to ${secs(s.to)} s${s.words ? `, ${s.words}` : ""}`), h("div", { class: `small ${s.sure === "sure" ? "muted" : "warn"}` }, `${s.people ? "Its camera and people" : "Its camera"}: ${s.said.replace(/^./, (c) => c.toLowerCase()).replace(": ", ", ")}`)), el);
    }), r.figures.map((f) => {
      const el = choose(S.who[f.id] || "", [["", "A plain block"], ...it.cast.map((c) => [c, c])], `Who ${f.name} is`, (v) => {
        for (const k of Object.keys(S.who)) if (v && S.who[k] === v) S.who[k] = ""; // one of the cast is one figure
        S.who[f.id] = v;
        for (const [k, x] of Object.entries(whos)) x.value = S.who[k] || "";
      });
      whos[f.id] = el;
      return h("div", { class: "cl-row" }, h("div", {}, h("b", {}, f.name)), el);
    })),
    h("p", { class: "small muted" }, "Your shots keep their lengths: where one is longer than the clip's, what happens is stretched over it. The camera of a shot that gets one is replaced. What you built yourself stays, and the clip's set then stands beside it."));
  }
  const boxes = {}, whos = {};

  async function lay() {
    const { it } = S;
    S.laying = true;
    paint();
    clear(go); add(go, spinner(), " Laying Out");
    try {
      const res = await api.blockout3dLayout(project, { scene, clip: it.clip, report: it.read.id, onto: S.onto, who: Object.fromEntries(it.read.figures.map((f) => [f.id, S.who[f.id] || ""])) });
      const rough = arr(res.cameras).filter((c) => c.sure !== "sure");
      m.close();
      onDone(res);
      if (res.same) return void toast("The scene has this layout already", "ok");
      const undo = button(act("undo"), { small: true, onClick: async () => {
        undo.disabled = true;
        try { await api.blockout3dUndo(project, scene, res.laid.scene3d.reply); toast("Undone", "ok"); onDone(null); } catch (e) { undo.disabled = false; toast(errorText(e), "error"); }
      } });
      afterSave(ctx, {}, `Laid out from ${it.clip}.${res.beside ? " Its set stands 200 m beside what was here." : ""}${rough.length ? ` Look at the ${rough.length === 1 ? "camera" : "cameras"} of ${rough.map((c) => shotName(c.shot)).join(", ")}: not sure.` : ""}`, { acts: [undo] });
    } catch (e) {
      S.laying = false;
      clear(go); add(go, h("span", {}, act("lay_out").words));
      paint();
      toast(errorText(e), "error");
    }
  }

  await pick.load();
  if (laid && laid.scene3d && !laid.scene3d.undone) {
    add(before, h("p", { class: "small muted" }, `This scene was laid out from ${laid.clip}, ${fmt.datetime(laid.date)}.`),
      sceneBlock(project, laid.scene3d, { onUndone: () => { m.close(); onDone(null); } }));
  }
  const m = modal({
    title: "Lay Out from a Clip", wide: true, onClose: stopPanel,
    body: [before, h("div", { class: "fm-sub" }, "1. The clip"), pick.els, h("div", { class: "fm-sub" }, "2. Its shots"), shots, third, fourth, h("div", { class: "row" }, go)],
  });
  const tick = async () => {
    if (!m.el.isConnected) return;
    if (!document.hidden && !pick.busy() && !S.busy && !S.laying && S.it && S.panel && S.panel.going()) await look();
    setTimeout(tick, LOOK_MS);
  };
  await look(null, true);
  setTimeout(tick, LOOK_MS);
}
