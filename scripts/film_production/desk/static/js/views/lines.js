// barsheet: a scene's spoken lines (on the Script step, one part per scene). Each line: speaker (cast or narrator),
// text, the voice it is spoken with (its own override marked, else the speaker's), time, note, and the out-of-date and
// missing-voice marks from GET affected. Lines are added, edited, removed and ordered through the field ops
// line.add / line.set / line.remove. No voice is made here.

import { api } from "../api.js";
import { h, clear, fmt, button, section, emptyState, errorText, discussButton } from "../ui.js";
import { activityButton } from "../activity.js";
import { openLineAdd, openLineForm } from "../forms.js";
import { runOp } from "../form.js";
import { openRun } from "../runs.js";
import { routineButton } from "../routines.js";

const arr = (x) => (Array.isArray(x) ? x : []);
const MARK = { "stale-voice": ["stale", "out of date"], missing: ["rejected", "no voice"] };

/** linesPart(ctx, title) -> {el, load(scene)}: the part is reread for a scene on every load. */
export function linesPart(ctx, title = "Lines") {
  const el = h("div", { class: "ln" });
  const P = { scene: null, seq: 0, busy: false };
  const out = h("div", { class: "fm-out" });

  async function load(scene) {
    if (scene) P.scene = scene;
    if (!P.scene) return;
    const seq = ++P.seq;
    let model;
    let aff;
    try {
      [model, aff] = await Promise.all([api.model(ctx.project, ctx.film), api.affected(ctx.project)]);
    } catch (e) {
      if (seq === P.seq) clear(el).appendChild(h("div", { class: "hint red" }, `The lines could not be read: ${errorText(e)}`));
      return;
    }
    if (seq !== P.seq || !el.isConnected) return;
    paint(model, aff);
  }

  async function move(ln, pos, dir) {
    if (P.busy) return;
    P.busy = true;
    clear(out);
    const res = await runOp(ctx.project, { op: "line.set", scene: P.scene, id: ln.id, pos }, { host: out });
    if (res) clear(out); // the new order is the answer; a refusal stays
    P.busy = false;
    P.refocus = { id: ln.id, dir }; // the moved line keeps the focus, on whichever of Up / Down is still usable
    if (ctx.refreshAll) await ctx.refreshAll().catch(() => {});
    await load();
  }

  function paint(model, aff) {
    const sc = arr(model && model.scenes).find((x) => x.sid === P.scene);
    const lines = sc ? arr(sc.lines) : [];
    const sounds = sc ? arr(sc.audio).filter((a) => a && a.made_from && typeof a.made_from === "object") : [];
    const cast = new Map(arr(model && model.cast).map((c) => [c.name, c]));
    const soundsOf = (id) => sounds.filter((a) => a.made_from.line === id);
    const marksOf = (key) => arr(aff && aff.affected).filter((x) => x.item === key && MARK[x.kind]);
    const active = document.activeElement;
    const focusKey = active && el.contains(active) ? active.dataset.focus : null;
    const after = () => { load(); };

    const rows = lines.map((ln, i) => {
      const key = `line:${P.scene}/${ln.id}`;
      const marks = marksOf(key);
      const kinds = [...new Set(marks.map((m) => m.kind))];
      const own = !!ln.voice_id;
      const speaker = cast.get(ln.who);
      const voiceName = !own && speaker && speaker.voice_name ? ` (${speaker.voice_name})` : "";
      const voice = ln.voice
        ? h("span", { class: "small" }, h("span", { class: "mono" }, ln.voice), voiceName, own ? h("span", { class: "pill draft", title: "This line has its own voice, over the speaker's" }, "own voice") : h("span", { class: "faint" }, " from the cast"))
        : kinds.includes("missing") ? null : h("span", { class: "small faint" }, "no voice");
      const up = button("Up", { small: true, kind: "ghost", disabled: i === 0, title: "Move the line one place earlier", onClick: () => move(ln, i, "up") });
      const down = button("Down", { small: true, kind: "ghost", disabled: i === lines.length - 1, title: "Move the line one place later", onClick: () => move(ln, i + 2, "down") });
      up.dataset.focus = `${ln.id}-up`;
      down.dataset.focus = `${ln.id}-down`;
      const edit = button("Edit", { small: true, onClick: () => openLineForm(ctx, P.scene, ln.id, after) });
      edit.dataset.focus = `${ln.id}-edit`;
      return h("li", { class: "ln-row", dataset: { line: ln.id } },
        h("div", { class: "row wrap ln-head" },
          h("span", { class: "mono faint" }, ln.id),
          h("strong", {}, ln.who || "(no speaker)"),
          ln.at_s !== null && ln.at_s !== undefined && ln.at_s !== "" ? h("span", { class: "small muted mono" }, fmt.tc(Number(ln.at_s))) : null,
          voice,
          kinds.map((k) => h("span", { class: `pill ${MARK[k][0]}` }, MARK[k][1])),
          h("span", { class: "spacer" }),
          up, down, edit,
          activityButton(ctx, key, `${P.scene} line ${ln.id}`),
          discussButton(ctx, key, `${P.scene} line ${ln.id}`)),
        h("div", { class: "ln-text" }, ln.text || ""),
        ln.note ? h("div", { class: "small muted" }, ln.note) : null,
        soundsOf(ln.id).length
          ? h("div", { class: "row wrap small" }, h("span", { class: "faint" }, "placed:"), soundsOf(ln.id).map((a) =>
              h("span", { class: "row ln-sound" }, h("span", { class: "mono" }, a.id), a.label ? ` ${a.label}` : "",
                a.made_from.current === false ? h("span", { class: "pill stale", title: "Made from an earlier text or voice of this line" }, "out of date") : h("span", { class: "faint" }, " (made from the line as it is)"))))
          : h("div", { class: "small faint" }, "no sound placed from this line"),
        marks.length ? h("ul", { class: "ln-why" }, marks.map((m) => h("li", { class: "small faint" }, m.text || m.kind))) : null);
    });

    clear(el).appendChild(section(title, {
      count: lines.length,
      actions: [
        lines.length ? button("Speak these lines", { small: true, title: "Prepare a voice run for this scene's lines: shows the characters it costs first", onClick: () => openRun(ctx, { kind: "voice", item: P.scene, label: P.scene }) }) : null,
        button("Add a line", { small: true, onClick: () => openLineAdd(ctx, P.scene, after) }),
      ],
    },
    h("p", { class: "small faint" }, "What is spoken in this scene, in order. A sound placed from a line goes out of date when its text or voice changes."),
    rows.length ? h("ol", { class: "ln-list" }, rows) : h("div", {}, emptyState("No lines yet."), h("div", { class: "row" }, routineButton(ctx, "sound-for-a-scene", "Run the routine: sound for a scene"))),
    out));
    const tries = P.refocus ? [`${P.refocus.id}-${P.refocus.dir}`, `${P.refocus.id}-${P.refocus.dir === "up" ? "down" : "up"}`, `${P.refocus.id}-edit`] : focusKey ? [focusKey, focusKey.replace(/-(up|down)$/, "-edit")] : [];
    P.refocus = null;
    for (const k of tries) {
      const back = el.querySelector(`[data-focus="${CSS.escape(k)}"]`);
      if (back && !back.disabled) {
        back.focus();
        break;
      }
    }
  }

  return { el, load };
}
