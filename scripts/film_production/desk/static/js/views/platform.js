// barsheet: the Platform screen (#/platform), outside any project. The platform's inbox of learnings, each with its
// text, project, source, state and the specialist's proposal, and the director's Accept or Decline in their own words;
// then the capability list, shown as text.

import { api } from "../api.js";
import { h, add, clear, fmt, pill, button, emptyState, errorText, toast, promptDialog, spinner, section } from "../ui.js";
import { richText } from "../claude.js";

const arr = (x) => (Array.isArray(x) ? x : []);
let live = null; // {el, ctx, sig, busy, seq, filter}

const STATE_PILL = { open: "none", proposed: "pending", accepted: "approved", closed: "superseded", declined: "rejected" };

async function refresh(L) {
  const mine = ++L.seq;
  const d = await api.platform();
  if (live !== L || mine !== L.seq) return;
  const sig = JSON.stringify(d);
  if (sig === L.sig) return;
  L.sig = sig;
  L.data = d;
  paint(L);
}

async function rule(L, item, ruling) {
  if (L.busy) return;
  const words = await promptDialog({
    title: `${ruling === "accept" ? "Accept" : "Decline"} ${item.id}`,
    text: item.proposal ? `The proposal: ${item.proposal.outcome}: ${item.proposal.text}` : "There is no proposal on this learning yet.",
    label: "Your words (needed): they are stored as typed",
    required: true,
    multiline: true,
    confirmLabel: ruling === "accept" ? "Accept" : "Decline",
    kind: ruling === "accept" ? "approve" : "reject",
    // the ruling is sent from the dialog: a refusal shows there and the words stay as typed
    act: async (w) => {
      const res = await api.platformRule({ id: item.id, ruling, words: w });
      toast(res && res.line ? res.line : ruling === "accept" ? "Accepted." : "Declined.", "ok");
    },
  });
  if (!words || live !== L) return;
  if (live === L) {
    L.sig = "";
    await refresh(L).catch((e) => toast(errorText(e), "error"));
  }
}

function itemCard(L, x) {
  const p = x.proposal;
  const ruled = x.ruling;
  const canRule = x.state === "open" || x.state === "proposed";
  return h("div", { class: "card pf-item" },
    h("div", { class: "row wrap" },
      h("span", { class: "mono small" }, x.id || ""),
      pill(STATE_PILL[x.state] || "none", x.state || "no state"),
      x.project ? h("a", { class: "small", href: `#/p/${encodeURIComponent(x.project)}` }, x.project) : h("span", { class: "small faint" }, "no world"),
      x.date ? h("span", { class: "small muted" }, fmt.date(x.date)) : null,
      x.by ? h("span", { class: "small muted" }, `by ${x.by}`) : null),
    h("p", { class: "pf-text" }, x.text || ""),
    x.source ? h("div", { class: "small faint" }, `source: ${x.source}`) : null,
    p ? h("div", { class: "pf-proposal" }, h("div", { class: "fm-sub" }, `Proposal: ${p.outcome || ""}`), h("p", { class: "small pf-text" }, p.text || "")) : h("div", { class: "small faint" }, "No proposal yet."),
    ruled ? h("div", { class: "small" }, `Your ruling, ${fmt.date(ruled.date)}: ${ruled.words}`) : null,
    arr(x.changed).length ? h("div", { class: "small muted" }, `changed: ${arr(x.changed).join(", ")}`) : null,
    x.note ? h("div", { class: "small muted" }, x.note) : null,
    h("div", { class: "row wrap" },
      canRule ? button("Accept", { kind: "approve", small: true, onClick: () => rule(L, x, "accept") }) : null,
      canRule ? button("Decline", { kind: "reject", small: true, onClick: () => rule(L, x, "decline") }) : null,
      button("Discuss", { kind: "small ghost", onClick: () => L.ctx.discuss && L.ctx.discuss("platform", "Film platform", { mode: "ask", text: `About ${x.id}: ` }) })));
}

function paint(L) {
  const d = L.data || {};
  const inbox = arr(d.inbox).filter((x) => x && typeof x === "object");
  const waiting = inbox.filter((x) => x.state === "open" || x.state === "proposed");
  const rest = inbox.filter((x) => !(x.state === "open" || x.state === "proposed"));
  const top = L.el.scrollTop;
  const caps = h("div", { class: "pf-caps" });
  if (typeof d.capabilities === "string" && d.capabilities.trim()) richText(caps, d.capabilities);
  else caps.appendChild(emptyState("No capability list yet (pipelines/film-platform/capabilities.md)."));
  clear(L.el).appendChild(h("div", { class: "pf" },
    h("div", { class: "row wrap pf-top" },
      h("p", { class: "small muted" }, "The platform conversation sits in the dock: the inbox, the capability list and the rules, outside any world."),
      h("span", { class: "spacer" }),
      button("Discuss with the platform specialist", { kind: "small", onClick: () => L.ctx.discuss && L.ctx.discuss("platform", "Film platform") })),
    section("Inbox: waiting on a ruling", { count: waiting.length },
      waiting.length ? h("div", { class: "col" }, waiting.map((x) => itemCard(L, x))) : emptyState("Nothing is waiting on a ruling.")),
    rest.length ? section("Ruled and closed", { count: rest.length }, h("div", { class: "col" }, [...rest].reverse().map((x) => itemCard(L, x)))) : null,
    section("Capabilities", {}, caps)));
  L.el.scrollTop = top;
}

export default {
  byClick: "A learning is ruled by click, in your own words: its Accept or Decline button on this page.",

  async mount(el, ctx) {
    const L = { el, ctx, sig: "", data: null, busy: false, seq: 0 };
    live = L;
    el.appendChild(h("div", { class: "muted" }, spinner(), " Reading the platform's inbox..."));
    try {
      await refresh(L);
    } catch (e) {
      if (live === L) clear(el).appendChild(h("div", { class: "banner red" }, errorText(e)));
    }
  },
  async update(ctx) {
    const L = live;
    if (!L) return;
    L.ctx = ctx;
    await refresh(L).catch(() => {});
  },
  unmount() {
    live = null;
  },
};
