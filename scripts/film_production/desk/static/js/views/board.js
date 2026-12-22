// barsheet: the worlds (#/). One card per world (a project folder and its ledger), and a way to start a new one.
// Renders from ctx.projects (the shell fetched it); refreshProjects() keeps it current.

import { api } from "../api.js";
import { openArchive } from "../backups.js";
import { h, add, clear, fmt, pill, button, emptyState, field, modal, errorText, toast, nextTask, missingText } from "../ui.js";

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;
const ASPECT_RE = /^\d+:\d+$/;

let live = null; // {el, ctx, others: open state of the "other folders" fold}

/** A world's way in: its only film's strip, else the world page (the shell decides). */
function projectHref(name) {
  return `#/p/${encodeURIComponent(name)}/f`;
}

function takesLine(t) {
  if (!t || !t.total) return h("span", { class: "faint" }, "no takes yet");
  const part = (n, state, word) => (n ? h("span", { class: "lib-tk" }, h("span", { class: `dot ${state}` }), `${n} ${word}`) : null);
  return h("span", { class: "lib-tks" },
    h("span", { class: "muted" }, `${t.total} ${t.total === 1 ? "take" : "takes"}`),
    part(t.approved, "approved", "approved"),
    part(t.rejected, "rejected", "rejected"),
    part(t.pending, "pending", "waiting"));
}

function thumbFor(p) {
  if (!p.thumb) return h("div", { class: "thumb placeholder lib-card-thumb" }, "no picture yet");
  const name = String(p.thumb).split("?")[0].split("/").pop() || "";
  const box = h("div", { class: "thumb lib-card-thumb" });
  const failed = () => {
    box.classList.add("placeholder");
    clear(box).appendChild(document.createTextNode(missingText({ name }, true)));
  };
  return add(box, h("img", { src: p.thumb, alt: "", loading: "lazy", on: { error: failed } }));
}

function projectCard(p) {
  if (p.error) {
    return h("div", { class: "card lib-card lib-card-error" },
      h("div", { class: "lib-card-body" },
        h("div", { class: "card-title truncate" }, p.title || p.name),
        h("div", { class: "mono muted small truncate" }, p.name),
        h("div", { class: "banner red small" }, p.error),
        h("div", { class: "small faint" }, "This world cannot be opened until its ledger loads.")));
  }
  const next = p.next || null;
  const stepText = next && next.step ? fmt.step(next.step) : "No step open";
  const nextLine = next ? [next.where, nextTask(next)].filter(Boolean).join(" · ") : "";
  return h("a", { class: `card link lib-card${p.waiting ? " waiting" : ""}`, href: projectHref(p.name) },
    thumbFor(p),
    h("div", { class: "lib-card-body" },
      h("div", { class: "card-title truncate", title: p.title || p.name }, p.title || p.name),
      h("div", { class: "mono muted small truncate" }, p.name),
      h("div", { class: "lib-card-step" }, stepText),
      nextLine ? h("div", { class: "small muted lib-clamp", title: nextLine }, nextLine) : null,
      p.waiting ? h("div", {}, pill("pending", `waiting on you: ${p.waiting}`)) : null,
      h("div", { class: "lib-card-facts small" },
        h("span", { class: "muted" }, `${p.scenes ?? 0} ${p.scenes === 1 ? "scene" : "scenes"}`),
        h("span", { class: "muted" }, `${fmt.money(p.spend_usd)} spent`),
        takesLine(p.takes)),
      h("div", { class: "small faint" }, [p.format_line, p.updated ? `updated ${fmt.date(p.updated)}` : ""].filter(Boolean).join(" · "))));
}

function othersFold(others) {
  if (!others || !others.length) return null;
  const n = others.length;
  const fold = h("details", { class: "lib-fold", open: !!live.othersOpen, on: { toggle: (e) => { if (live) live.othersOpen = e.currentTarget.open; } } },
    h("summary", {}, `${n} other ${n === 1 ? "folder" : "folders"} without a film ledger`),
    h("ul", { class: "lib-plain" }, others.map((o) =>
      h("li", {},
        h("span", { class: "mono" }, o.name),
        h("span", { class: "faint small" }, o.ledger === "other" ? "  has a ledger of another kind" : "  no ledger")))));
  return fold;
}

function draw() {
  const L = live;
  if (!L) return;
  const top = L.el.scrollTop;
  const data = L.ctx.projects;
  clear(L.el);
  const list = (data && data.projects) || [];
  L.el.appendChild(h("div", { class: "lib-board" },
    h("div", { class: "row lib-board-head" },
      h("span", { class: "muted" }, list.length ? `${list.length} ${list.length === 1 ? "world" : "worlds"}` : ""),
      h("span", { class: "spacer" }),
      button("Open an archive", { onClick: () => openArchive(L.ctx) }),
      button("New world", { kind: "primary", onClick: () => newProject(L.ctx) })),
    list.length
      ? h("div", { class: "grid lib-cards" }, list.map(projectCard))
      : emptyState("No worlds yet. Start one with New world."),
    othersFold(data && data.others)));
  L.el.scrollTop = top;
}

export function newProject(ctx) {
  const name = h("input", { class: "input", type: "text", autocomplete: "off", attrs: { spellcheck: "false" }, placeholder: "zephyros_fury" });
  const title = h("input", { class: "input", type: "text", autocomplete: "off", placeholder: "Zephyros Fury" });
  const aspect = h("input", { class: "input", type: "text", value: "16:9", autocomplete: "off" });
  const fps = h("input", { class: "input", type: "number", value: "24", min: "1", step: "1" });
  const length = h("input", { class: "input", type: "number", min: "1", step: "any", placeholder: "optional" });
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let busy = false;

  const submit = async () => {
    if (busy) return;
    const nm = name.value.trim();
    const ti = title.value.trim();
    const asp = aspect.value.trim();
    problem.textContent = "";
    if (!NAME_RE.test(nm)) {
      problem.textContent = "The folder name needs letters or digits to start, then only letters, digits, dot, dash and underscore.";
      return name.focus();
    }
    if (!ti) {
      problem.textContent = "Give the world a title.";
      return title.focus();
    }
    const body = { name: nm, title: ti };
    if (asp) {
      if (!ASPECT_RE.test(asp)) {
        problem.textContent = "The aspect is two numbers with a colon, like 16:9.";
        return aspect.focus();
      }
      body.aspect = asp;
    }
    if (fps.value.trim()) {
      const f = Number(fps.value);
      if (!Number.isInteger(f) || f <= 0) {
        problem.textContent = "Frames per second must be a whole number above zero.";
        return fps.focus();
      }
      body.fps = f;
    }
    if (length.value.trim()) {
      const n = Number(length.value);
      if (!Number.isFinite(n) || n <= 0) {
        problem.textContent = "Length is a number of seconds above zero.";
        return length.focus();
      }
      body.length = n;
    }
    busy = true;
    try {
      const res = await api.createProject(body);
      m.close();
      try {
        await ctx.refreshProjects();
      } catch {
        // the project exists; the board catches up on the next refresh
      }
      toast(`Started ${ti}.`, "ok");
      ctx.navigate(projectHref((res && res.name) || nm));
    } catch (e) {
      problem.textContent = errorText(e);
    } finally {
      busy = false;
    }
  };

  const m = modal({
    title: "New world",
    body: [
      field("Folder name", name, "Letters, digits, dot, dash and underscore. It names the folder under projects/. The world starts with one film of the same title."),
      field("Title", title),
      h("div", { class: "lib-fields3" }, field("Aspect", aspect), field("Frames per second", fps), field("Length in seconds", length)),
      problem,
    ],
    actions: [{ label: "Cancel", kind: "ghost" }, { label: "Create world", kind: "primary", onClick: () => submit() }],
  });
  for (const input of [name, title, aspect, fps, length]) {
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") submit();
    });
  }
}

export default {
  async mount(el, ctx) {
    const L = { el, ctx, othersOpen: false };
    live = L;
    if (ctx.projects) draw();
    else el.appendChild(h("div", { class: "muted" }, "Loading projects..."));
    let fresh;
    try {
      fresh = await ctx.refreshProjects();
    } catch (e) {
      if (live !== L) return;
      if (!ctx.projects) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
      else toast(errorText(e), "error");
      return;
    }
    if (live !== L) return;
    // ctx is a snapshot taken before the fetch: carry the fresh answer forward
    L.ctx = Object.assign({}, ctx, { projects: fresh });
    draw();
  },

  update(ctx) {
    if (!live) return;
    live.ctx = ctx;
    draw();
  },

  unmount() {
    live = null;
  },
};
