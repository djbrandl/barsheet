// barsheet desk: the shared field form. Every Save is one `POST set` op carrying only the fields the director changed; a
// refusal is shown beside the field it names (else under the Save); a re-read never replaces what was typed; beside
// every Save sits "Review ramifications" (off by default, remembered in this browser; a dialog has one, in its footer). After a save a form of
// one thing closes with a short notice (forms.js); one that stays open says so and lists what no longer agrees.

import { api } from "./api.js";
import { h, add, clear, button, field, errorText } from "./ui.js";
import { stepHref } from "./nav.js";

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

// The shell's starter of a ramify turn (set by main.js): (change) -> "started" or a sentence saying why not.
let ramifyStarter = null;

/** main.js hands over how a ramifications review is started in the changed item's discussion. */
export function setRamifyStarter(fn) {
  ramifyStarter = typeof fn === "function" ? fn : null;
}

// ----------------------------------------------------------------------------- item links
/** The film named by the open address (#/p/<world>/f/<film>/...), or null. */
function addressFilm() {
  const m = /^#\/p\/[^/]+\/f\/([^/]+)/.exec(location.hash || "");
  try {
    return m ? decodeURIComponent(m[1]) : null;
  } catch {
    return null;
  }
}

/**
 * The step and place of an item key (a thread key). `model` (GET model) says which film a scene, shot, job or take is
 * in; what it does not say, and a world item (cast, place, lock, library entry), opens on `film`, else on the film in the
 * address. A page outside a film gives `film`: with none the link can only reach the world page.
 */
export function itemHref(project, key, model, film = null) {
  const k = String(key || "");
  const i = k.indexOf(":");
  const kind = i < 0 ? k : k.slice(0, i);
  const id = i < 0 ? "" : k.slice(i + 1);
  const scenes = (model && model.scenes) || [];
  const here = film || addressFilm() || ((model && model.films && model.films[0]) || {}).id || null;
  const filmOf = (sc) => (sc && sc.film) || here;
  const sceneById = (sid) => scenes.find((s) => s.sid === sid) || null;
  const sceneOfJob = (jid) => scenes.find((s) => (s.jobs || []).some((j) => j.id === jid)) || null;
  const to = (film, step, item) => stepHref(project, film, step, item);
  switch (kind) {
    case "story":
      return to(here, "idea");
    case "script":
    case "line":
      return to(id ? filmOf(sceneById(id.split("/")[0])) : here, "script");
    case "scene":
      return to(filmOf(sceneById(id)), "storyboard", id);
    case "rung": {
      const [sid, rung] = id.split("/");
      const film = filmOf(sceneById(sid));
      return ["previs", "blockout", "refs"].includes(rung) ? to(film, "assets", k) : to(film, "storyboard", sid);
    }
    case "shot": {
      const sc = scenes.find((s) => (s.shots || []).some((x) => x.id === id));
      return sc ? `${to(filmOf(sc), "storyboard", sc.sid)}/${enc(id)}` : to(here, "storyboard");
    }
    case "job":
      return to(filmOf(sceneOfJob(id)), "shots", id);
    case "take": {
      const [jid, n] = id.split("/");
      const href = to(filmOf(sceneOfJob(jid)), "pick", jid);
      return n ? `${href}/${enc(n)}` : href;
    }
    case "timeline":
    case "audio": {
      const sid = id.split("/")[0];
      return to(filmOf(sceneById(sid)), "cut", sid);
    }
    case "cast":
    case "library":
    case "lock":
    case "look":
      return to(here, "assets", k);
    case "location":
      return to(here, "assets", `place:${id}`);
    case "ref":
      return to(here, "assets");
    case "session":
      return `${stepHref(project)}/sessions`;
    case "film": {
      // film:<fid>, film:<fid>/story, film:<fid>/script
      const [fid, part] = id.split("/");
      return to(fid || here, part === "story" ? "idea" : part === "script" ? "script" : "film");
    }
    default:
      return to(here, "film");
  }
}

/** Words for an item key, from the model when it can name it. */
export function itemLabel(key, model) {
  const k = String(key || "");
  if (k === "project") return "the world";
  if (k.startsWith("film:")) {
    const [fid, part] = k.slice(5).split("/");
    const f = ((model && model.films) || []).find((x) => x.id === fid);
    const name = f && f.title ? `the film ${f.title}` : `film ${fid}`;
    return part === "story" ? `${name}: its idea` : part === "script" ? `${name}: its script` : name;
  }
  if (k.startsWith("library:") && model) {
    const e = (model.library || []).find((x) => `library:${x.id}` === k);
    if (e) return `${e.id} (${e.path})`;
  }
  return k.replace(/^location:/, "place:").replace(/^session:/, "session notes:").replace(":", " ");
}

/** The thread an item key is discussed in: the item's own key (the server has a `library:` kind). */
export function threadOf(key) {
  return String(key || "");
}

// ----------------------------------------------------------------------------- after a save
/** What the tool wants the director to know about a save, each a plain sentence: its notices, not what it did. */
export const saveNotices = (res) => (Array.isArray(res && res.lines) ? res.lines : [])
  .map((x) => /^(?:notice|note|warning): (.+)$/.exec(x)).filter(Boolean).map((m) => m[1][0].toUpperCase() + m[1].slice(1));

/** "Saved", its notices, and "What no longer agrees" (item, text, cause), each row linking to its item. */
export function resultView(project, res, model) {
  const affected = Array.isArray(res && res.affected) ? res.affected.filter((x) => x && typeof x === "object") : null;
  return h("div", { class: "fm-result", attrs: { role: "status" } },
    res && res.ok ? h("div", { class: "fm-sub" }, "Saved") : null,
    saveNotices(res).map((l) => h("div", { class: "small amber" }, l)),
    affected === null
      ? h("div", { class: "small faint" }, "The list of what no longer agrees could not be read after this save.")
      : affected.length ? affectedList(project, affected, model, "What no longer agrees") : null);
}

// What no longer agrees, by the kind fp gives it, in words.
const AFFECTED_WORDS = {
  "stale-take": "made from older inputs",
  "stale-package": "package out of date",
  "changed-file": "file changed",
  length: "lengths disagree",
  "older-than": "older than what it follows",
  missing: "missing",
  continuity: "scenes contradict",
};

/** The mechanical list of what no longer agrees, with a count in its label. Each row names its item once. */
export function affectedList(project, affected, model, title, onRamify, { rowLabel = "Review ramifications of this change" } = {}) {
  if (!affected.length) return h("div", { class: "small muted" }, `${title || "Out of date"}: nothing.`);
  return h("div", { class: "fm-affected" },
    title ? h("div", { class: "fm-sub" }, `${title} (${affected.length})`) : null,
    h("ul", { class: "fm-afflist" }, affected.map((x) => {
      const href = itemHref(project, x.item, model);
      const id = String(x.item || "").slice(String(x.item || "").indexOf(":") + 1);
      // fp's sentence usually names the item already ("job j_a has takes and..."): then the sentence is the link
      const named = !!id && String(x.text || "").includes(id);
      return h("li", {},
        h("div", { class: "fm-aff-head" },
          named
            ? h("a", { class: "fm-aff-item", href }, x.text)
            : [h("a", { class: "fm-aff-item", href }, itemLabel(x.item, model)), x.text ? h("span", { class: "small" }, `: ${x.text}`) : null],
          x.kind ? h("span", { class: "pill stale" }, AFFECTED_WORDS[x.kind] || x.kind.replace(/-/g, " ")) : null,
          h("span", { class: "spacer" }),
          onRamify ? button(rowLabel, { kind: "small ghost", onClick: () => onRamify(x) }) : null),
        x.cause ? h("div", { class: "small faint" }, x.cause) : null);
    })));
}

/**
 * Run one op: the ramify wish goes with it, the result is shown in `host`. Resolves the answer, or null on a
 * refusal (its sentence shown in `host`, or beside the field `place(message)` returns). `view(project, res, model)`: what a
 * save shows, in place of the tool's lines and what no longer agrees; null for nothing.
 */
export async function runOp(project, body, { host, ramify, model, place, view = resultView } = {}) {
  const send = { ...body };
  if (ramify && ramify.checked()) send.ramify = true;
  if (host) clear(host);
  try {
    const res = await api.set(project, send);
    if (host) add(host, view(project, res, model));
    if (res && res.change && res.change.ramify) {
      // the box was ticked: Claude reviews the change in the changed item's discussion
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
    case "own":
      return v;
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
    case "own":
      return spec.send(v);
    case "int": {
      const t = v.trim();
      if (t === "" && spec.clearable) return { value: "" };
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

/** `set` takes the server's value: a text box's defaultValue is what is saved (keys.js, ui.js modal). */
function buildControl(spec, onInput) {
  const label = spec.label;
  switch (spec.kind) {
    case "own":
      return spec.control(onInput);
    case "area": {
      const el = h("textarea", { class: "textarea", rows: spec.rows || 3, attrs: { "aria-label": label } });
      el.addEventListener("input", onInput);
      return { el, get: () => el.value, set: (v) => { el.value = el.defaultValue = v; }, focus: () => el.focus() };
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
      return { el: h("div", { class: "row" }, a, h("span", { class: "faint small" }, "to"), b), get: () => [a.value, b.value], set: ([x, y]) => { a.value = a.defaultValue = x; b.value = b.defaultValue = y; }, focus: () => a.focus() };
    }
    default: {
      const type = spec.kind === "int" || spec.kind === "num" ? "number" : "text";
      const el = h("input", { class: `input${type === "number" ? " narrow" : ""}`, type, step: spec.kind === "num" ? "any" : undefined, placeholder: spec.placeholder || "", attrs: { "aria-label": label } });
      el.addEventListener("input", onInput);
      return { el, get: () => el.value, set: (v) => { el.value = el.defaultValue = v; }, focus: () => el.focus(), line: true };
    }
  }
}

// ----------------------------------------------------------------------------- the form
/**
 * fieldForm({project, op, fixed, fields, values, title, saveLabel, model, onSaved, extra})
 * fields: [{key, label, kind: text|area|int|num|select|bool|checks|list|range|own, options?, hint?, required?, rows?,
 *           boxText?, clearable? (int, num: empty clears), empty?, says? (lower-case words a refusal names the field by),
 *           own: control(onInput) -> {el, get, set, focus} and send(value) -> {value} or {error}}]
 * values: the server's values by key, and `from_notes`: the keys whose words came from session notes, which their fields say. `fixed`: the op's identifying args (sid, scene, id, name...).
 * Resolves nothing; returns {el, refresh(values), dirty(), focus()}.
 * A field marked `required` is always sent (an add); the rest only when changed. Fields marked `fold` stand together in one
 * closed part under the others. onSaved(res, sent): `sent` holds the control values that were saved; what was typed since
 * stays in the form as an unsaved change, and res.unsaved says so: a form that closes on its save stays open then. An add
 * takes no typing while it is saved.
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
  const folded = fields.filter((f) => f.fold);
  const inner = h("div", { class: "fm-fields" });
  const fold = folded.length ? h("details", { class: "fm-fold" }, h("summary", { class: "small" }, `More: ${folded.map((f) => (f.short || f.label).toLowerCase()).join(", ")}`), inner) : null;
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
    const origin = h("div", { class: "small muted" });
    rows.set(spec.key, { spec, ctl, problem, origin });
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
    (spec.fold ? inner : body).appendChild(h("div", { class: `fm-row${spec.kind === "area" || spec.kind === "checks" || spec.kind === "own" ? " wide" : ""}` },
      field(spec.label + (spec.required ? " (needed)" : ""), ctl.el, spec.hint), origin, problem));
  }

  /** The row whose field a refusal names: "<key> must ...", or its fp flag "--<key>". */
  const place = (message) => {
    const spot = named(String(message));
    if (spot && fold && inner.contains(spot)) fold.open = true;
    return spot;
  };
  const named = (m) => {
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
    const sent = Object.fromEntries(keys.map((k) => [k, rows.get(k).ctl.get()]));
    let bad = false;
    for (const k of keys) {
      const r = rows.get(k);
      const out = toBody(r.spec, sent[k]);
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
    const adds = fields.some((f) => f.required);
    const at = document.activeElement;
    if (adds) body.inert = inner.inert = true;
    const res = await runOp(project, send, { host: result, ramify, model, place });
    busy = false;
    if (adds) {
      body.inert = inner.inert = false;
      if (!res && at && (body.contains(at) || inner.contains(at))) at.focus();
    }
    if (res) {
      // what was sent is now the server's value: the form is clean until the re-read says otherwise
      for (const k of keys) {
        server[k] = sent[k];
        const { ctl, origin } = rows.get(k);
        origin.textContent = "";
        if (same(ctl.get(), sent[k])) ctl.set(sent[k]); // the dialog's guard reads what is typed against what was set
      }
      res.unsaved = !adds && dirtyKeys().length > 0;
      if (onSaved) await onSaved(res, sent);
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
      r.origin.textContent = (next.from_notes || []).includes(r.spec.key) ? "From your session notes: stays off Google until you write it yourself." : "";
    }
    sync();
  }

  refresh(values);
  const el = h("div", { class: "fm" },
    title ? h("h3", { class: "fm-title" }, title) : null,
    body,
    fold,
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
