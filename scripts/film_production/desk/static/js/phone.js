// barsheet: the phone's page, served by the phone's own listener (desk/phone.py) and by nothing else. It pairs with the
// code the desk shows, then lists the takes that wait: watch, approve in one tap, reject in the desk's own dialog, a note.
// A verdict leaves a line at the foot of the page with Undo, for as long as the PC takes one back.
// A card stays as it is while the list is read again, so a clip that plays and words half typed are never taken away.

import { api, ApiError, patience } from "./api.js";
import { h, add, clear, fmt, button, field, emptyState, errorText, refusalWords, toast, overlayOpen } from "./ui.js";
import { rejectTake, verdictNotices } from "./verdicts.js";
import { STEP_LABELS } from "./nav.js";

const BEAT_MS = 15000;
const ANSWER_MS = 12000; // under a beat: a PC that sleeps gives no answer at all
patience.ms = 20000; // then the buttons are free again; the PC may still have saved it
patience.words = "The PC gave no answer in 20 seconds, so this page does not know whether it was saved. Check at the desk. A take that was ruled leaves this list.";
patience.late = () => add(clear(unsure), h("div", { class: "banner amber" }, patience.words)); // it stays; a toast goes
const arr = (x) => (Array.isArray(x) ? x : []);
const root = document.getElementById("phone");
const cards = new Map(); // key -> {el, take, seen, notes, text}
let symptoms = [];
let seq = 0;
let ruling = false;

const head = h("h1", { class: "section-title", tabindex: "-1" }, "Takes");
const trouble = h("div", { class: "ph-trouble", attrs: { role: "status" } });
const unsure = h("div", { attrs: { role: "status" } });
const list = h("div", {});
const said = h("div", { class: "ph-said", attrs: { role: "status" } }); // after the list: it holds to the foot of the screen
const page = h("div", { hidden: true }, head, trouble, unsure, list, said);
const door = h("div", { hidden: true });
add(root, page, door);

// ----------------------------------------------------------------------------- pairing
function showPair() {
  page.hidden = true;
  if (!door.hidden) return; // the code being typed stays
  door.hidden = false;
  const code = h("input", { class: "input", type: "text", maxLength: 7, attrs: { inputmode: "numeric", autocomplete: "one-time-code" } });
  const problem = h("div", { class: "red", attrs: { role: "alert" } });
  let busy = false;
  const form = h("form", { class: "ph-pair", on: { submit: async (e) => {
    e.preventDefault();
    if (busy) return;
    clear(problem);
    if (code.value.replace(/[^0-9]/g, "").length !== 6) {
      problem.textContent = "The code has six digits.";
      return;
    }
    busy = true;
    try {
      await api.phonePair(code.value);
      door.hidden = true;
      await look();
    } catch (err) {
      problem.textContent = errorText(err);
      code.select();
    } finally {
      busy = false;
    }
  } } },
  h("h1", { class: "section-title" }, "Pair this phone"),
  field("The six digits the PC shows, under Waiting on you, Review from your phone", code),
  problem,
  h("button", { class: "btn primary", type: "submit" }, "Pair"));
  add(clear(door), form);
  code.focus();
}

// ----------------------------------------------------------------------------- what was ruled, and Undo
function saidLine(title, verdict, res) {
  const route = arr(res.route);
  const words = h("div", { tabindex: "-1" }, h("b", {}, title), verdict === "approve" ? " is approved." : " is rejected.");
  const line = h("div", { class: "banner col" }, words,
    route.length ? h("ul", {}, route.map((r) => h("li", {}, [`${r.label}: back to ${STEP_LABELS[r.step] || r.step}`, r.where || r.first].filter(Boolean).join(", ")))) : null,
    verdictNotices(res));
  if (res.undo) {
    const undo = button("Undo", { onClick: async () => {
      undo.disabled = true;
      try {
        await api.phoneUndo(res.undo.id);
        clear(line).append(h("div", { tabindex: "-1" }, h("b", {}, title), " waits on you again."));
        line.firstChild.focus({ preventScroll: true });
        setTimeout(() => line.remove(), 8000);
        look();
      } catch (e) {
        undo.disabled = false;
        failed(e);
      }
    } });
    words.after(undo);
  }
  setTimeout(() => line.remove(), (res.undo ? res.undo.seconds : 60) * 1000);
  for (const old of [...said.children]) if (old.about === title) old.remove(); // what was said of this take before
  line.about = title;
  said.prepend(line);
  words.focus({ preventScroll: true });
}

// ----------------------------------------------------------------------------- a take
function noteLines(notes) {
  return arr(notes).map((n) => h("li", {},
    h("span", { class: "small muted" }, [n.by === "director" ? "You" : n.by === "claude" ? "Claude" : "", typeof n.t === "number" ? `at ${fmt.tc(n.t)}` : ""].filter(Boolean).join(", "), " "),
    String(n.text ?? "")));
}

const reportWords = (g) => (!g ? "No Gemini review yet." : g.stale ? "Gemini's report is of an earlier file." : `Gemini's report${g.date ? ` of ${fmt.date(g.date)}` : ""} is on the desk, on Pick.`);

function makeCard(world, t) {
  const c = { take: t, seen: t.seen };
  const name = `Take ${t.take} of ${t.job}`;
  const where = `, ${world.title}`;
  c.title = `${name}${where}`;
  c.text = h("textarea", { class: "textarea", rows: 2 });
  c.notes = h("ul", { class: "ph-notes" });
  c.gemini = h("div", { class: "small muted" });
  const clip = h("div", {});
  let video = null;
  const load = () => {
    video = h("video", { controls: true, preload: "metadata", playsInline: true, src: t.url, attrs: { "aria-label": name } });
    video.addEventListener("error", () => {
      video = null;
      stamp();
      add(clear(clip), h("div", { class: "banner col" }, "The clip did not play. The connection may have dropped, or this phone cannot play it.", button("Try again", { onClick: load })));
    });
    for (const ev of ["pause", "seeked", "timeupdate"]) video.addEventListener(ev, stamp);
    clear(clip).appendChild(video);
  };
  if (!t.url) clip.appendChild(h("div", { class: "banner" }, "There is no video to show here. Rule on this take at the desk."));

  const at = h("input", { type: "checkbox" });
  const atWords = h("span", {});
  const atLine = h("label", { class: "row small", hidden: true }, at, atWords);
  function stamp() {
    const t0 = video ? video.currentTime : 0;
    atLine.hidden = !(t0 > 0);
    atWords.textContent = `At ${fmt.tc(t0)}, where the clip stands`;
  }
  if (t.url) load();

  const saveNote = button("Save note", { onClick: async () => {
    const text = c.text.value.trim();
    if (!text) {
      toast("Write the note first.", "error");
      c.text.focus();
      return;
    }
    saveNote.disabled = true;
    try {
      const body = { job: t.job, take: t.take, text, seen: c.seen };
      if (!atLine.hidden && at.checked) body.t = Math.round(video.currentTime * 1000) / 1000;
      await api.takeNote(world.name, body);
      if (c.text.value.trim() === text) c.text.value = ""; // words added meanwhile stay
      toast("Note saved.", "ok");
      look();
    } catch (e) {
      failed(e);
    } finally {
      saveNote.disabled = false;
    }
  } });

  const rule = async (verdict) => {
    if (ruling) return;
    if (c.text.value.trim()) { // the card goes with the verdict
      toast("The note on this take is not saved. Save it or clear it first.", "error");
      c.text.focus();
      return;
    }
    ruling = true;
    if (video) video.pause();
    try {
      const extra = { seen: c.seen };
      const res = verdict === "approve" ? await api.takeVerdict(world.name, { ...extra, job: t.job, take: t.take, verdict })
        : await rejectTake(world.name, t.job, t.take, symptoms, where, extra);
      if (res) {
        c.ruled = true;
        saidLine(c.title, verdict, res);
      }
    } catch (e) {
      failed(e);
    } finally {
      ruling = false;
      look();
    }
  };

  c.acts = t.url ? h("div", { class: "ph-acts" },
    button("Approve", { kind: "approve", onClick: () => rule("approve") }), button("Reject", { onClick: () => rule("reject") })) : null;
  c.write = t.url ? h("div", { class: "col" }, field("A note on this take", c.text), atLine, saveNote) : null;
  c.gone = h("div", {});
  c.el = h("article", { class: "ph-take", attrs: { "aria-label": c.title } },
    h("div", {}, h("b", {}, name), h("div", { class: "small muted" }, [t.film, t.scene_name].filter(Boolean).join(" · "))),
    clip, c.gemini, c.gone, c.acts, c.notes, c.write);
  c.update = (now) => {
    const sig = JSON.stringify([now.notes, now.gemini]);
    if (sig === c.sig) return;
    c.sig = sig;
    c.gemini.textContent = reportWords(now.gemini);
    add(clear(c.notes), noteLines(now.notes));
  };
  c.update(t);
  return c;
}

/** A take that left the list, or whose file changed, while words for it are still unsaved: the words stay to be copied. */
function leave(key, c) {
  if (c.left) return;
  if (c.ruled || !c.text.value.trim()) {
    c.el.remove();
    cards.delete(key);
    return;
  }
  c.left = true;
  if (c.acts) c.acts.remove();
  c.write.querySelector("button").remove();
  add(clear(c.gone), h("div", { class: "banner amber" },
    h("div", {}, "This take no longer waits as it was shown here: it was ruled, removed or replaced. Your words below are not saved."),
    button("Close", { onClick: () => { c.el.remove(); cards.delete(key); } })));
}

// ----------------------------------------------------------------------------- the list
function draw(d) {
  symptoms = arr(d.symptoms);
  const worlds = arr(d.worlds);
  const now = new Map();
  const unread = new Set(worlds.filter((w) => w.error).map((w) => w.name)); // its takes may still wait: their cards stay
  for (const w of worlds) for (const t of arr(w.takes)) now.set(JSON.stringify([w.name, t.job, t.take, t.seen]), [w, t]);
  for (const [key, c] of [...cards]) if (!now.has(key) && !unread.has(JSON.parse(key)[0])) leave(key, c);
  const total = now.size;
  head.textContent = total ? `${total} ${total === 1 ? "take waits" : "takes wait"} on you` : unread.size ? "No take waits on you in the worlds that could be read" : "No take waits on you";
  // every section in order; a card that is already in its place is not moved, which would stop its clip
  const rows = [];
  for (const [key, c] of cards) if (c.left && !now.has(key)) rows.push([key, c.el]);
  for (const w of worlds) {
    rows.push([`h:${w.name}`, null, w.title]);
    if (w.error) {
      rows.push([`e:${w.name}`, null, null]);
      for (const [key, c] of cards) if (!c.left && JSON.parse(key)[0] === w.name) rows.push([key, c.el]);
    }
    for (const t of arr(w.takes)) {
      const key = JSON.stringify([w.name, t.job, t.take, t.seen]);
      let c = cards.get(key);
      if (!c || c.left) { // new, or back after a revert: the words typed on it come along
        const words = c ? c.text.value : "";
        cards.set(key, (c = makeCard(w, t)));
        c.text.value = words;
      } else c.update(t);
      rows.push([key, c.el]);
    }
  }
  if (!rows.length) rows.push(["none", null, null]);
  const old = new Map([...list.children].map((el) => [el.dataset.k, el]));
  const nodes = rows.map(([k, el, title]) => {
    const node = el || old.get(k) || (k === "none" ? emptyState("Every take in every world has your verdict.")
      : k.startsWith("e:") ? h("p", { class: "red" }, "This world could not be read, so new takes in it are not listed.") : h("h2", { class: "ph-world" }));
    if (title) node.textContent = title;
    node.dataset.k = k;
    return node;
  });
  for (const el of [...list.children]) if (!nodes.includes(el)) el.remove();
  nodes.forEach((n, i) => { if (list.children[i] !== n) list.insertBefore(n, list.children[i] || null); });
}

function failed(e) {
  if (e && e.status === 401) showPair();
  else toast(refusalWords(e), "error");
}

let looking = 0;
async function look() {
  const mine = ++seq;
  looking += 1;
  let timer = 0;
  try {
    const late = new Promise((_, no) => { timer = setTimeout(() => no(new ApiError("no answer", 0)), ANSWER_MS); });
    const d = await Promise.race([api.phoneTakes(), late]);
    if (mine !== seq) return;
    door.hidden = true;
    page.hidden = false;
    clear(trouble);
    draw(d);
  } catch (e) {
    if (mine !== seq) return;
    if (e && e.status === 401) showPair();
    else {
      page.hidden = !door.hidden;
      add(clear(trouble), h("div", { class: "banner amber" }, e && e.status === 0
        ? "The PC is not answering. Phone review may be off, or the PC asleep." : errorText(e)));
    }
  } finally {
    clearTimeout(timer);
    looking -= 1;
  }
}

setInterval(() => { if (!document.hidden && door.hidden && !overlayOpen() && !looking) look(); }, BEAT_MS);
document.addEventListener("visibilitychange", () => { if (!document.hidden && door.hidden) look(); });
look();
