// Film Desk: the shared field form. Every Save is one `POST set` op carrying only the fields the director changed; a
// refusal is shown beside the field it names (else under the Save); a re-read never replaces what was typed; beside
// every Save sits "Review ramifications" (off by default, remembered in this browser; a dialog has one, in its footer). After a save the form shows the
// tool's lines and what no longer agrees, each row a link to its item.

import { api } from "./api.js";
import { h, add, clear, button, field, errorText } from "./ui.js";

const RAMIFY_KEY = "film-desk.ramify";
const enc = encodeURIComponent;

// ----------------------------------------------------------------------------- the ramify wish
function ramifyStored() {
  try {
    return localStorage.getItem(RAMIFY_KEY) === "1";
  } catch {
    return false;
  }
}

// While a form dialog builds its forms, they share the dialog's one checkbox (in its footer) instead of making their own.
let dialogRamify = null;

/** Build a dialog's forms with `toggle` as the one "Review ramifications" checkbox every save in it reads. */
export function withDialogRamify(toggle, build) {
  const prev = dialogRamify;
  dialogRamify = toggle;
  try {
    return build();
  } finally {
    dialogRamify = prev;
  }
}

/**
 * The "Review ramifications" checkbox: {el, checked()}; its state is remembered for every form in this browser. Inside
 * a form dialog it is the dialog's own checkbox: `el` is null (h() skips it) and `checked` reads the footer's box.
 */
export function ramifyToggle() {
  if (dialogRamify) return { el: null, checked: dialogRamify.checked };
  const box = h("input", { type: "checkbox", checked: ramifyStored() });
  box.addEventListener("change", () => {
    try {
      localStorage.setItem(RAMIFY_KEY, box.checked ? "1" : "0");
    } catch {
      // no storage: the choice holds for this form only
    }
  });
  return {
    el: h("label", { class: "fm-ramify small", title: "After the save, Claude reviews what this change touches and files a flag for each problem it finds." }, box, " Review ramifications"),
    checked: () => box.checked,
  };
}

// The changes saved with the wish to review them, newest first; part 2 starts the review turn from these.
const CHANGES = [];

/** The last saved change of an item that asked for a review of its ramifications, or null. */
export function lastChange(item) {
  return CHANGES.find((c) => c.item === item) || null;
}

// The shell's starter of a ramify turn (set by main.js): (change) -> "started" or a sentence saying why not.
let ramifyStarter = null;

/** main.js hands over how a ramifications review is started in the changed item's discussion. */
export function setRamifyStarter(fn) {
  ramifyStarter = typeof fn === "function" ? fn : null;
}

function remember(change) {
  if (!change || typeof change.id !== "string") return;
  CHANGES.unshift(change);
  CHANGES.length = Math.min(CHANGES.length, 50);
}

// ----------------------------------------------------------------------------- item links
/**
 * The screen of an item key (a thread key): `model` (GET model) places a shot or a library entry; without it a shot
 * opens its storyboard and an entry the references.
 */
export function itemHref(project, key, model) {
  const base = `#/p/${enc(project)}`;
  const k = String(key || "");
  const i = k.indexOf(":");
  const kind = i < 0 ? k : k.slice(0, i);
  const id = i < 0 ? "" : k.slice(i + 1);
  const scenes = (model && model.scenes) || [];
  switch (kind) {
    case "story":
    case "script":
      return `${base}/text`;
    case "scene":
      return `${base}/story/${enc(id)}`;
    case "rung": {
      const [sid, rung] = id.split("/");
      return rung === "refs" || rung === "stills" ? `${base}/refs` : `${base}/story/${enc(sid)}`;
    }
    case "shot": {
      const sc = scenes.find((s) => (s.shots || []).some((x) => x.id === id));
      return sc ? `${base}/story/${enc(sc.sid)}/${enc(id)}` : `${base}/story`;
    }
    case "job":
      return `${base}/takes/${enc(id)}`;
    case "take": {
      const [jid, n] = id.split("/");
      return `${base}/takes/${enc(jid)}${n ? "/" + enc(n) : ""}`;
    }
    case "timeline":
      return `${base}/timeline/${enc(id)}`;
    case "audio":
      return `${base}/timeline/${enc(id.split("/")[0])}`;
    case "cast":
    case "location":
    case "ref":
    case "library":
      return `${base}/refs`;
    default:
      return base;
  }
}

/** Words for an item key, from the model when it can name it. */
export function itemLabel(key, model) {
  const k = String(key || "");
  if (k === "project") return "the project";
  if (k.startsWith("library:") && model) {
    const e = (model.library || []).find((x) => `library:${x.id}` === k);
    if (e) return `${e.id} (${e.path})`;
  }
  return k.replace(":", " ");
}

/** The thread an item key is discussed in: the item's own key (the server has a `library:` kind). */
export function threadOf(key) {
  return String(key || "");
}

// ----------------------------------------------------------------------------- after a save
/** The tool's lines and "What no longer agrees" (item, text, cause), each row linking to its item. */
export function resultView(project, res, model) {
  const lines = Array.isArray(res && res.lines) ? res.lines.filter((x) => typeof x === "string" && x.trim()) : [];
  const affected = Array.isArray(res && res.affected) ? res.affected.filter((x) => x && typeof x === "object") : null;
  const fields = Array.isArray(res && res.change && res.change.fields) ? res.change.fields.filter((f) => f && f.field) : [];
  return h("div", { class: "fm-result", attrs: { role: "status" } },
    // what was saved, and its new value: the before struck, the after in full ink
    fields.length
      ? h("div", { class: "fm-saved" }, h("div", { class: "fm-sub" }, "Saved"),
          h("ul", { class: "fm-savedlist" }, fields.map((f) => h("li", {},
            h("span", { class: "mono small muted" }, f.field), " ",
            f.before ? [h("del", { class: "faint" }, f.before), h("span", { class: "faint", attrs: { "aria-label": "becomes" } }, " \u2192 ")] : null,
            h("span", {}, f.after === "" || f.after === null || f.after === undefined ? "(empty)" : f.after)))))
      : res && res.ok ? h("div", { class: "fm-sub" }, "Saved") : null,
    lines.length ? h("div", { class: "fm-lines" }, lines.map((l) => h("div", { class: "fm-line mono small" }, l))) : null,
    affected === null
      ? h("div", { class: "small faint" }, "The list of what no longer agrees could not be read after this save.")
      : affectedList(project, affected, model, "What no longer agrees"));
}

/** The mechanical list of what no longer agrees, with a count in its label. */
export function affectedList(project, affected, model, title, onRamify, { rowLabel = "Review ramifications of this change" } = {}) {
  if (!affected.length) return h("div", { class: "small muted" }, `${title || "Out of date"}: nothing.`);
  return h("div", { class: "fm-affected" },
    title ? h("div", { class: "fm-sub" }, `${title} (${affected.length})`) : null,
    h("ul", { class: "fm-afflist" }, affected.map((x) =>
      h("li", {},
        h("div", { class: "fm-aff-head" },
          h("a", { class: "fm-aff-item", href: itemHref(project, x.item, model) }, itemLabel(x.item, model)),
          x.kind ? h("span", { class: "pill stale" }, x.kind) : null,
          h("span", { class: "spacer" }),
          onRamify ? button(rowLabel, { kind: "small ghost", onClick: () => onRamify(x) }) : null),
        h("div", { class: "small" }, x.text || ""),
        x.cause ? h("div", { class: "small faint" }, x.cause) : null))));
}

/**
 * Run one op: the ramify wish goes with it, the result is shown in `host`. Resolves the answer, or null on a
 * refusal (its sentence shown in `host`, or beside the field `place(message)` returns).
 */
export async function runOp(project, body, { host, ramify, model, place } = {}) {
  const send = { ...body };
  if (ramify && ramify.checked()) send.ramify = true;
  if (host) clear(host);
  try {
    const res = await api.set(project, send);
    if (host) add(host, resultView(project, res, model));
    if (res && res.change && res.change.ramify) {
      remember(res.change);
      // the box was ticked: Claude reviews the change in the changed item's discussion, in the dock
      const said = ramifyStarter ? ramifyStarter(res.change) : "The review could not be started from here.";
      if (host) add(host, h("div", { class: `small ${said === "started" ? "muted" : "amber"}` },
        said === "started" ? `Claude is reviewing the ramifications in the discussion of ${itemLabel(res.change.item, model)}.` : said));
    }
    return res;
  } catch (e) {
    const message = errorText(e);
    const spot = place ? place(message) : null;
    if (spot) add(clear(spot), refusalView(e));
    else if (host) add(host, refusalView(e));
    return null;
  }
}

/** A refusal: its one sentence, and any further lines the tool gave under it. What was typed stays in its fields. */
export function refusalView(e) {
  const lines = e && Array.isArray(e.lines) ? e.lines.filter((x) => typeof x === "string" && x.trim()) : [];
  return h("div", { class: "fm-refusal", attrs: { role: "alert" } },
    h("div", { class: "hint red" }, errorText(e)),
    lines.length ? h("div", { class: "fm-lines" }, lines.map((l) => h("div", { class: "fm-line mono small" }, l))) : null);
}

// ----------------------------------------------------------------------------- values
const asText = (v) => (v === null || v === undefined ? "" : Array.isArray(v) ? v.join(", ") : String(v));

/** A field's value as its control holds it, from the server's value. */
function toControl(spec, v) {
  switch (spec.kind) {
    case "bool":
      return !!v;
    case "checks":
      return Array.isArray(v) ? v.map(String) : [];
    case "range":
      return Array.isArray(v) && v.length === 2 ? [asText(v[0]), asText(v[1])] : ["", ""];
    default:
      return asText(v);
  }
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** The control's value as the op takes it; {error} when it cannot be sent. */
function toBody(spec, v) {
  switch (spec.kind) {
    case "int": {
      const t = v.trim();
      if (!/^-?\d+$/.test(t)) return { error: "Enter a whole number." };
      return { value: Number(t) };
    }
    case "num": {
      const t = v.trim();
      if (t === "" && spec.clearable) return { value: "" };
      const n = Number(t);
      if (t === "" || !Number.isFinite(n)) return { error: "Enter a number." };
      return { value: n };
    }
    case "list":
      return { value: v.split(",").map((x) => x.trim()).filter(Boolean) };
    case "range": {
      const [a, b] = v.map((x) => x.trim());
      const lo = Number(a);
      const hi = Number(b);
      if (a === "" || b === "" || !Number.isFinite(lo) || !Number.isFinite(hi)) return { error: "Enter the start and the end in seconds." };
      return { value: [lo, hi] };
    }
    default:
      return { value: v };
  }
}

// ----------------------------------------------------------------------------- controls
function optionsOf(spec) {
  const raw = typeof spec.options === "function" ? spec.options() : spec.options || [];
  return raw.map((o) => (Array.isArray(o) ? o : [String(o), String(o)]));
}

function buildControl(spec, onInput) {
  const label = spec.label;
  switch (spec.kind) {
    case "area": {
      const el = h("textarea", { class: "textarea", rows: spec.rows || 3, attrs: { "aria-label": label } });
      el.addEventListener("input", onInput);
      return { el, get: () => el.value, set: (v) => { el.value = v; }, focus: () => el.focus() };
    }
    case "select": {
      const el = h("select", { class: "select", attrs: { "aria-label": label } });
      const fill = (v) => {
        clear(el);
        const opts = optionsOf(spec);
        if (!opts.some(([value]) => value === v)) el.appendChild(h("option", { value: v }, v === "" ? "(none)" : v));
        for (const [value, text] of opts) el.appendChild(h("option", { value }, text));
        el.value = v;
      };
      el.addEventListener("change", onInput);
      return { el, get: () => el.value, set: fill, focus: () => el.focus() };
    }
    case "bool": {
      const el = h("input", { type: "checkbox", attrs: { "aria-label": label } });
      el.addEventListener("change", onInput);
      return { el: h("label", { class: "row fm-check" }, el, h("span", { class: "small" }, spec.boxText || "on")), get: () => el.checked, set: (v) => { el.checked = !!v; }, focus: () => el.focus() };
    }
    case "checks": {
      const host = h("div", { class: "fm-checks", attrs: { role: "group", "aria-label": label } });
      let boxes = [];
      const fill = (v) => {
        clear(host);
        const opts = optionsOf(spec);
        for (const extra of v) if (!opts.some(([value]) => value === extra)) opts.push([extra, `${extra} (not listed)`]);
        boxes = opts.map(([value, text]) => {
          const b = h("input", { type: "checkbox", value, checked: v.includes(value) });
          b.addEventListener("change", onInput);
          host.appendChild(h("label", { class: "fm-checkitem small" }, b, " ", text));
          return b;
        });
        if (!opts.length) host.appendChild(h("span", { class: "small faint" }, spec.empty || "none to choose from"));
      };
      return { el: host, get: () => boxes.filter((b) => b.checked).map((b) => b.value), set: fill, focus: () => (boxes[0] ? boxes[0].focus() : null) };
    }
    case "range": {
      const a = h("input", { class: "input narrow", type: "number", step: "0.01", attrs: { "aria-label": `${label}: start, seconds` } });
      const b = h("input", { class: "input narrow", type: "number", step: "0.01", attrs: { "aria-label": `${label}: end, seconds` } });
      a.addEventListener("input", onInput);
      b.addEventListener("input", onInput);
      return { el: h("div", { class: "row" }, a, h("span", { class: "faint small" }, "to"), b), get: () => [a.value, b.value], set: ([x, y]) => { a.value = x; b.value = y; }, focus: () => a.focus() };
    }
    default: {
      const type = spec.kind === "int" || spec.kind === "num" ? "number" : "text";
      const el = h("input", { class: `input${type === "number" ? " narrow" : ""}`, type, step: spec.kind === "num" ? "any" : undefined, placeholder: spec.placeholder || "", attrs: { "aria-label": label } });
      el.addEventListener("input", onInput);
      return { el, get: () => el.value, set: (v) => { el.value = v; }, focus: () => el.focus(), line: true };
    }
  }
}

// ----------------------------------------------------------------------------- the form
/**
 * fieldForm({project, op, fixed, fields, values, title, saveLabel, model, onSaved, extra})
 * fields: [{key, label, kind: text|area|int|num|select|bool|checks|list|range, options?, hint?, required?, rows?,
 *           boxText?, clearable?, empty?, says? (lower-case words a refusal names the field by)}]
 * values: the server's values by key. `fixed`: the op's identifying args (sid, scene, id, name...).
 * Resolves nothing; returns {el, refresh(values), dirty(), focus()}.
 * A field marked `required` is always sent (an add); the rest only when changed.
 */
export function fieldForm({ project, op, fixed = {}, fields, values = {}, title, saveLabel = "Save", model, onSaved, extra }) {
  let server = {};
  const rows = new Map(); // key -> {spec, ctl, problem}
  const result = h("div", { class: "fm-out" });
  const status = h("span", { class: "small muted", attrs: { role: "status" } });
  const ramify = ramifyToggle();
  let busy = false;

  const dirtyKeys = () => [...rows.values()].filter((r) => r.spec.required || !same(r.ctl.get(), server[r.spec.key])).map((r) => r.spec.key);
  const sync = () => {
    const n = dirtyKeys().filter((k) => !rows.get(k).spec.required).length;
    status.textContent = n ? `${n} unsaved ${n === 1 ? "change" : "changes"}` : "";
    // aria-disabled, not disabled: a disabled button drops the keyboard focus to the page while the save runs
    saveBtn.setAttribute("aria-disabled", busy ? "true" : "false");
  };

  const body = h("div", { class: "fm-fields" });
  for (const spec of fields) {
    const ctl = buildControl(spec, () => sync());
    const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
    if (ctl.line) {
      // Enter saves; preventDefault so the same key press does not go on to press anything else
      ctl.el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) {
          e.preventDefault();
          save();
        }
      });
    }
    rows.set(spec.key, { spec, ctl, problem });
    if (spec.onPick) {
      // a pick may fill other fields (a voice fills its name); a field the director typed in is left as it is
      ctl.el.addEventListener("change", () => {
        for (const [k, v] of Object.entries(spec.onPick(ctl.get()) || {})) {
          const r = rows.get(k);
          if (r && same(r.ctl.get(), server[k])) r.ctl.set(v);
        }
        sync();
      });
    }
    body.appendChild(h("div", { class: `fm-row${spec.kind === "area" || spec.kind === "checks" ? " wide" : ""}` },
      field(spec.label + (spec.required ? " (needed)" : ""), ctl.el, spec.hint), problem));
  }

  /** The row whose field a refusal names: "<key> must ...", or its fp flag "--<key>". */
  const place = (message) => {
    const m = String(message);
    for (const { spec, problem } of rows.values()) {
      const flag = `--${spec.key.replace(/_/g, "-")}`;
      if (m.startsWith(`${spec.key} `) || m.includes(`${flag} `) || m.includes(`${flag}=`) || m.endsWith(flag)) return problem;
    }
    // a refusal in words ("The aspect 'wide' is not width:height"): a field's `says` names the words it is called by
    const low = m.toLowerCase();
    for (const { spec, problem } of rows.values()) {
      if (Array.isArray(spec.says) && spec.says.some((w) => low.includes(w))) return problem;
    }
    return null;
  };

  async function save() {
    if (busy) return;
    for (const r of rows.values()) r.problem.textContent = "";
    clear(result);
    const keys = dirtyKeys();
    const send = { op, ...fixed };
    let bad = false;
    for (const k of keys) {
      const r = rows.get(k);
      const out = toBody(r.spec, r.ctl.get());
      if (out.error) {
        r.problem.textContent = out.error;
        bad = true;
      } else send[k] = out.value;
    }
    if (bad) return;
    // an add (a form with needed fields) always goes to the server, which says what is missing
    if (!fields.some((f) => f.required) && !keys.length) {
      add(result, h("div", { class: "small muted" }, "Nothing changed."));
      return;
    }
    busy = true;
    sync();
    const res = await runOp(project, send, { host: result, ramify, model, place });
    busy = false;
    if (res) {
      // what was sent is now the server's value: the form is clean until the re-read says otherwise
      for (const k of keys) server[k] = rows.get(k).ctl.get();
      if (onSaved) await onSaved(res);
    }
    sync();
  }

  const saveBtn = button(saveLabel, { kind: "primary small", onClick: () => save() });

  /** Take the server's values; a field the director has changed and not saved keeps what was typed. */
  function refresh(next) {
    for (const r of rows.values()) {
      const v = toControl(r.spec, next[r.spec.key]);
      const touched = Object.hasOwn(server, r.spec.key) && !same(r.ctl.get(), server[r.spec.key]);
      if (!touched) r.ctl.set(v);
      else if (r.spec.kind === "select" || r.spec.kind === "checks") {
        // the options may have changed; keep the director's choice
        const keep = r.ctl.get();
        r.ctl.set(keep);
      }
      server[r.spec.key] = v;
    }
    sync();
  }

  refresh(values);
  const el = h("div", { class: "fm" },
    title ? h("h3", { class: "fm-title" }, title) : null,
    body,
    extra || null,
    h("div", { class: "row wrap fm-foot" }, saveBtn, ramify.el, status),
    result);
  return {
    el,
    refresh,
    dirty: () => dirtyKeys().some((k) => !rows.get(k).spec.required),
    focus: () => {
      const first = rows.values().next().value;
      if (first) first.ctl.focus();
    },
  };
}

/** A one-op action button (remove, grade, write package...) with its own ramify box and result line. */
export function opAction({ project, label, kind = "small", body, confirm, model, onDone }) {
  const result = h("div", { class: "fm-out" });
  const ramify = ramifyToggle();
  let busy = false;
  const btn = button(label, {
    kind,
    onClick: async () => {
      if (busy) return;
      const b = typeof body === "function" ? await body() : body;
      if (!b) return;
      if (confirm && !(await confirm())) return;
      busy = true;
      btn.setAttribute("aria-disabled", "true"); // not disabled: that would drop the focus
      const res = await runOp(project, b, { host: result, ramify, model });
      busy = false;
      btn.setAttribute("aria-disabled", "false");
      if (res && onDone) await onDone(res);
    },
  });
  return { el: h("div", { class: "fm-action" }, h("div", { class: "row wrap" }, btn, ramify.el), result), button: btn, result };
}
