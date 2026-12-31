// barsheet: a scene's blockout beside the clip it was laid out from (3D Blockout, #/p/<world>/f/<film>/blockout/<scene>/beside). One clock
// moves both: each shot plays with its own stretch of the clip, whatever the lengths of the others. A note written here stands on the
// shot, at its moment, and says what it is to change: the blockout, the video prompt or the story.

import { h, add, clear, fmt, button, attempt, errorText, isTyping, overlayOpen, modal, spinner } from "../ui.js";
import { act, byAi, relabel } from "../icons.js";
import { NOTE_FOR } from "../schema.js";
import { api } from "../api.js";
import { titleOf, numberOf, say } from "../names.js";
import { held, hold, letGo } from "../kept.js";
import { setBar, afterSave } from "../bar.js";
import { stepHref } from "../nav.js";

const SPEEDS = [0.25, 0.5, 1];
const DRIFT_S = 0.2; // while playing, a video is put back in place only past this; what is less it makes up by playing a little faster or slower
const INTO = 0.25; // of a frame: a cut is shown by its first frame, never by the last one before it
const arr = (x) => (Array.isArray(x) ? x : []);
const secs = (t) => `${Number(t).toFixed(2)} s`;
export const besideHref = (ctx, scene) => `${stepHref(ctx.project, ctx.film, "blockout", scene)}/beside`;

/** The shot that plays at t; the last one from its end on. */
export const shotAt = (shots, t) => shots.find((s) => t < s.to - 1e-6) || shots[shots.length - 1] || null;
/** Where the clip is while the blockout is at t: as far into the shot's stretch of it, and no further than its last frame. null: the shot got none of it. */
export function clipTime(shots, t, fps) {
  const s = shotAt(shots, t);
  return s && s.clip ? Math.min(s.clip[0] + Math.max(0, t - s.from), Math.max(s.clip[0], s.clip[1] - 1 / fps)) + INTO / fps : null;
}
/** Whether the clip has run out in the shot that plays at t, so that it holds its last frame. */
export function holds(shots, t, fps) {
  const s = shotAt(shots, t);
  return Boolean(s && s.clip && t - s.from >= s.clip[1] - s.clip[0] - 1 / fps);
}
/** One video where the clock says, at `rate`: exactly (force), or only when it has drifted. want: null, it has nothing to show. run: it plays on; else it stands. */
export function follow(v, want, { rate, run, force }) {
  const off = want === null ? 0 : want - v.currentTime;
  if (Math.abs(off) > (force || !run ? 0.005 : DRIFT_S)) v.currentTime = want;
  const pace = rate * (run && !force && Math.abs(off) > 0.01 && Math.abs(off) <= DRIFT_S ? 1 + Math.sign(off) * Math.min(0.1, Math.abs(off)) : 1);
  if (Math.abs(v.playbackRate - pace) > 0.005) v.playbackRate = pace;
  if (run && want !== null && v.src) { if (v.paused) v.play().catch(() => {}); } else if (!v.paused) v.pause();
}
/** What an assistant is asked to do with the notes for one thing. */
export function asked(about, notes) {
  const rows = notes.map((n) => `- ${n.shot}, ${secs(n.t)} into it: ${n.text}`).join("\n");
  return about === "blockout"
    ? `Change this scene's 3D blockout after my notes, each at its moment of a shot:\n${rows}\nChange only what they ask for. Then say in one line each what you did, and which one you could not do and why.`
    : `Work my notes on the story into this scene's beats and shots, each at its moment of a shot:\n${rows}\nChange only what they ask for. Then say in one line each what you changed, and which one you did not and why.`;
}

/** -> {el, update(ctx), destroy()} */
export function besideView(first, scene) {
  let ctx = first, D = null, at = 0, playing = false, rate = 1, sound = "clip", opened = false, raf = 0, last = 0, dead = false, seq = 0;
  const draft = `beside:${ctx.project}\n${scene}`;
  const shots = () => arr(D && D.shots);
  const end = () => (shots().length ? shots()[shots().length - 1].to : 0);
  const notes = () => shots().flatMap((s) => arr(s.notes).map((n) => ({ ...n, shot: s.id, at: Math.min(s.from + (n.t || 0), s.to) }))).sort((a, b) => a.at - b.at);

  // ---- the two videos and their clock
  const video = (what) => h("video", { class: "rev-video", preload: "auto", playsInline: true, attrs: { "aria-label": what } });
  const clip = video("The clip"), block = video("The blockout");
  const clipSays = h("div", { class: "sb-cap" }), blockSays = h("div", { class: "sb-cap" }), none = h("div", { class: "thumb placeholder rev-vmissing" });
  const videos = h("div", { class: "rev-videos two" }, h("div", {}, clipSays, clip, none), h("div", {}, blockSays, block));
  const playBtn = button(act("play"), { small: true, onClick: () => toggle() });
  const timeEl = h("span", { class: "rev-time mono" });
  const range = h("input", { class: "rev-scrub", type: "range", min: 0, max: 0, step: "any", value: 0, attrs: { "aria-label": "Position in the scene" } });
  const speedBtns = SPEEDS.map((r) => button(`${r}x`, { small: true, onClick: () => { rate = r; place(false); reflect(); } }));
  const SOUNDS = [["clip", "Clip"], ["block", "Blockout"], ["none", "None"]];
  const soundBtns = SOUNDS.map(([k, words]) => button(words, { small: true, onClick: () => { sound = k; reflect(); } }));
  const strip = h("div", { class: "sb-strip" }), pins = h("div", { class: "sb-pins" });

  function reflect() {
    relabel(playBtn, act(playing ? "pause" : "play"));
    SPEEDS.forEach((r, i) => speedBtns[i].setAttribute("aria-pressed", String(r === rate)));
    SOUNDS.forEach(([k], i) => soundBtns[i].setAttribute("aria-pressed", String(k === sound)));
    clip.muted = sound !== "clip";
    block.muted = sound !== "block";
  }
  function place(force) {
    const s = shotAt(shots(), at), c = D ? clipTime(shots(), at, D.fps) : null;
    follow(block, D ? Math.min(at, Math.max(0, end() - 1 / D.fps)) + INTO / D.fps : null, { rate, run: playing, force });
    follow(clip, c === null ? null : c - D.clip.from, { rate, run: playing && !holds(shots(), at, D.fps), force });
    clip.hidden = c === null;
    none.hidden = c !== null;
    none.textContent = D && D.clip ? "Nothing of the clip was laid out for this shot." : (D && D.no_clip) || "No clip was laid out in this scene.";
    range.value = String(at);
    timeEl.textContent = `${fmt.tc(at)} / ${fmt.tc(end())}`;
    clipSays.textContent = c === null ? "The clip" : `${titleOf(`library:${D.clip.id}`)}, ${fmt.tc(c)}`;
    blockSays.textContent = D && D.v ? `Blockout ${D.v}, ${fmt.tc(at)}` : "The blockout";
    if (s) {
      where.textContent = `${fmt.tc(at)}, ${secs(at - s.from)} into ${titleOf(`shot:${s.id}`)}`;
      for (const b of strip.children) b.setAttribute("aria-current", String(b.dataset.shot === s.id));
    }
  }
  const frame = (now) => {
    raf = 0;
    if (dead || !playing) return;
    at = Math.min(end(), at + ((now - last) / 1000) * rate);
    last = now;
    if (at >= end()) playing = false;
    place(!playing);
    if (playing) raf = requestAnimationFrame(frame);
    else reflect();
  };
  function toggle() {
    playing = !playing && end() > 0;
    if (playing && at >= end()) at = 0;
    last = performance.now();
    place(true);
    reflect();
    if (playing && !raf) raf = requestAnimationFrame(frame);
  }
  function pause() {
    if (!playing) return;
    playing = false;
    place(true);
    reflect();
    chose();
  }
  function seek(t) {
    at = Math.min(Math.max(0, Number(t) || 0), end());
    last = performance.now();
    place(true);
    if (!playing) chose();
  }
  /** The other pages of the scene open on the shot that is looked at here. */
  const chose = () => { const s = shotAt(shots(), at); if (s && !dead) ctx.chose(s.id); };
  const step = (dir) => { pause(); seek((Math.round(at * D.fps) + dir) / D.fps); };
  range.addEventListener("input", () => seek(range.value));
  range.addEventListener("pointerup", () => range.blur()); // the space and arrow keys go back to the videos
  for (const v of [clip, block]) {
    v.addEventListener("loadedmetadata", () => place(true));
    v.addEventListener("click", () => toggle());
  }

  // ---- the note at this moment
  const where = h("span", { class: "small muted" });
  const area = h("textarea", { class: "textarea", rows: 3, placeholder: "What should change here", attrs: { "aria-label": "Your note" }, dataset: { key: `beside:${scene}`, kept: "" } });
  const kept = held(draft) || {};
  area.value = kept.text || "";
  const pick = (value) => h("select", { class: "input", attrs: { "aria-label": "What the note is for" } }, Object.entries(NOTE_FOR).map(([k, words]) => h("option", { value: k, selected: k === value }, words)));
  const about = pick(kept.for || "blockout");
  const keep = () => { hold(draft, area.value.trim() ? { text: area.value, for: about.value } : null); addIt.disabled = !area.value.trim(); };
  const addIt = button(act("note_moment", "Add Note"), { small: true, disabled: !area.value.trim(), onClick: () => send() });
  area.addEventListener("focus", pause);
  area.addEventListener("input", keep);
  about.addEventListener("change", keep);
  area.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } });

  async function write(body, said) {
    const res = await attempt(() => api.set(ctx.project, body));
    if (!res || dead) return null;
    afterSave(ctx, res, said, { after: () => read() });
    await read();
    return res;
  }
  async function send() {
    const s = shotAt(shots(), at), text = area.value.trim();
    if (!s || !text || addIt.disabled) return;
    addIt.disabled = true;
    const done = await write({ op: "note.add", shot: s.id, for: about.value, t: Math.round((at - s.from) * 1000) / 1000, text, on: D.v }, "Note added.");
    if (done) { letGo(draft); area.value = ""; }
    addIt.disabled = !area.value.trim();
  }
  function edit(n) {
    const text = h("textarea", { class: "textarea", rows: 4, attrs: { "aria-label": "Your note" } });
    text.value = n.text;
    const what = pick(n.for);
    modal({ title: "Edit Note", body: [what, text], actions: [
      { label: act("save"), kind: "primary", onClick: async (close) => { if (text.value.trim() && await write({ op: "note.set", shot: n.shot, id: n.id, for: what.value, text: text.value.trim() }, "Note saved.")) close(); } },
      { label: act("cancel"), kind: "ghost" }] });
    text.focus();
  }

  // ---- the notes
  const list = h("div", { class: "sb-list" });
  const row = (n) => h("div", { class: "sb-note" },
    button(fmt.tc(n.at), { small: true, kind: "ghost mono", title: "Go to this moment", onClick: () => { pause(); seek(n.at); } }),
    h("div", {}, h("div", {}, say(n.text)), h("div", { class: "small faint" }, [numberOf(`shot:${n.shot}`), `${secs(n.t || 0)} in`, n.on ? `written over ${n.on}` : ""].filter(Boolean).join(", "))),
    h("label", { class: "small" }, h("input", { type: "checkbox", checked: Boolean(n.done), on: { change: () => write({ op: "note.set", shot: n.shot, id: n.id, [n.done ? "open" : "done"]: true }, n.done ? "Open again." : "Done.") } }), " Done"),
    button(act("write"), { small: true, kind: "ghost", onClick: () => edit(n) }),
    button(act("delete_note"), { small: true, kind: "ghost", onClick: () => write({ op: "note.remove", shot: n.shot, id: n.id }, "Note deleted.") }));
  const doThem = (what, rows) => button(byAi(act("do_notes")), { small: true, onClick: () => { pause(); ctx.discuss(`scene:${scene}`, titleOf(`scene:${scene}`), { mode: "do", send: true, text: asked(what, rows) }); } });

  function drawNotes() {
    const all = notes(), open = all.filter((n) => !n.done), done = all.filter((n) => n.done);
    add(clear(pins), open.map((n) => h("button", { class: `sb-pin ${n.for}`, type: "button", title: `${NOTE_FOR[n.for]}: ${n.text}`, style: { left: `${(n.at / (end() || 1)) * 100}%` }, attrs: { "aria-label": `Note at ${fmt.tc(n.at)}` }, on: { click: () => { pause(); seek(n.at); } } })));
    add(clear(list), Object.entries(NOTE_FOR).map(([what, words]) => {
      const rows = open.filter((n) => n.for === what);
      return rows.length ? h("section", {}, h("div", { class: "row wrap" }, h("h2", {}, words), h("span", { class: "spacer" }),
        what === "prompt" ? h("span", { class: "small muted" }, "The next prompt built for these shots has them. ", h("a", { href: stepHref(ctx.project, ctx.film, "shoot", `scene:${scene}`) }, "Takes")) : what === "blockout" ? [h("span", { class: "small muted" }, "They change the 3D scene. Export Blockout there, and the new version stands here."), doThem(what, rows)] : doThem(what, rows)), rows.map(row)) : null;
    }), all.length ? null : h("p", { class: "muted" }, "No notes yet. Pause where something should change and write it down."),
    done.length ? h("details", { class: "fold-p" }, h("summary", {}, `Done (${done.length})`), done.map(row)) : null);
  }


  function draw() {
    const show = Boolean(D.v && shots().length && D.video && D.video.url);
    body.hidden = !show;
    why.hidden = show;
    clear(why).append(D.why || (show ? "" : "The blockout's video is not on this PC."));
    if (show) {
      for (const [v, file] of [[clip, D.clip && D.clip.file], [block, D.video]]) {
        const url = file && file.exists !== false && file.url ? file.url : "";
        if ((v.dataset.url || "") !== url) { v.dataset.url = url; if (url) v.src = url; else { v.removeAttribute("src"); v.load(); } }
      }
      range.max = String(end());
      const open = !opened && shots().find((s) => s.id === ctx.place.shot); // the shot that was chosen on another page of the scene
      if (open) at = open.from;
      opened = true;
      add(clear(strip), shots().map((s) => h("button", { class: "sb-shot", type: "button", title: titleOf(`shot:${s.id}`), style: { flexGrow: String(s.to - s.from) }, dataset: { shot: s.id }, on: { click: () => seek(s.from) } }, numberOf(`shot:${s.id}`))));
      drawNotes();
      if (at > end()) at = end();
      place(!playing);
    }
    bar();
  }
  function bar() {
    const open = notes().filter((n) => !n.done).length;
    setBar({ state: D.v ? `Blockout ${D.v}. ${open === 1 ? "1 open note" : `${open || "No"} open notes`}.` : "No blockout yet.", what: "the blockout", of: `${scene}/beside`,
      main: { label: act("open_3d"), key: "3d", href: stepHref(ctx.project, ctx.film, "blockout", scene) } });
  }

  async function read() {
    const mine = ++seq;
    try {
      const got = await api.blockout3dBeside(ctx.project, scene);
      if (dead || mine !== seq) return;
      D = got;
      draw();
    } catch (e) {
      if (dead || mine !== seq) return;
      if (D) return void attempt(() => { throw e; });
      body.hidden = true;
      clear(why).append(errorText(e));
    }
  }

  const onKey = (e) => {
    if (dead || !D || body.hidden || e.ctrlKey || e.metaKey || e.altKey || isTyping(e) || overlayOpen()) return;
    const on = e.target && e.target.closest ? e.target.closest("button, a, summary, select, input") : null;
    if (e.key === " ") { if (on && on !== playBtn && on !== range) return; if (!e.repeat) toggle(); }
    else if (e.key === "ArrowLeft" || e.key === "ArrowRight") step(e.key === "ArrowLeft" ? -1 : 1);
    else if (e.key.toLowerCase() === "n") area.focus();
    else return;
    e.preventDefault();
  };
  const onKeyUp = (e) => { if (e.key === " " && e.target === playBtn) e.preventDefault(); }; // the key has already played or paused
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", onKeyUp);

  const group = (words, buttons) => h("div", { class: "rev-opt" }, h("span", { class: "faint small" }, words), h("div", { class: "rev-seg", attrs: { role: "group", "aria-label": words } }, buttons));
  const why = h("p", {}, spinner(), " Reading the blockout...");
  const body = h("div", { hidden: true }, videos,
    h("div", { class: "rev-controls" },
      h("div", { class: "row rev-scrubrow" }, playBtn, button(act("frame_back"), { small: true, onClick: () => step(-1) }), button(act("frame_forward"), { small: true, onClick: () => step(1) }), timeEl,
        h("span", { class: "spacer" }), group("Speed", speedBtns), group("Sound", soundBtns)),
      h("div", { class: "sb-line" }, pins, range, strip)),
    h("div", { class: "sb-new" }, h("div", { class: "row wrap" }, h("h2", {}, "Note at this moment"), where), area, h("div", { class: "row wrap" }, h("label", { class: "row small" }, "For", about), addIt)),
    list);
  const el = h("div", { class: "col-p sb" }, why, body);
  reflect();
  return {
    el,
    update(next) { ctx = next; read(); },
    destroy() {
      dead = true;
      if (raf) cancelAnimationFrame(raf);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("keyup", onKeyUp);
      for (const v of [clip, block]) { v.pause(); v.removeAttribute("src"); v.load(); }
    },
  };
}
