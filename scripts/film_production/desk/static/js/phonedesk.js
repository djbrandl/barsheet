// barsheet: "Review from your phone" on Waiting on you: the dialog that turns phone review on and off, shows the address and
// the code, and lists the paired phones. The server decides everything (desk/phone.py); while the dialog is open it reads
// the state every two seconds, so a phone that pairs shows up. The phone's own page is phone.js.

import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, spinner, errorText, refusalWords } from "./ui.js";

const WHAT = "A phone you pair can watch the takes that wait on you, approve or reject them, and leave notes. It reaches nothing else: no run, no spending, no form, no conversation, no other file.";
const arr = (x) => (Array.isArray(x) ? x : []);

export function phoneButton(ctx) {
  return button("Review from your phone", { small: true, onClick: () => openPhone(ctx) });
}

function openPhone(ctx) {
  const body = h("div", { class: "col" }, spinner());
  const problem = h("div", { class: "hint red", attrs: { role: "alert" } });
  let open = true;
  let sig = "";
  let seq = 0;
  let busy = false;
  let picked = "";

  const press = async (what, sent) => {
    if (busy) return;
    busy = true;
    const mine = ++seq; // a read on its way must not draw over this answer
    clear(problem);
    try {
      const st = await api.phoneSet(what, sent);
      if (open && mine === seq) draw(st);
      if (what === "on" || what === "off") ctx.refreshHealth().catch(() => {}); // the top bar's "phone review on"
    } catch (e) {
      problem.textContent = refusalWords(e);
    } finally {
      busy = false;
    }
  };

  const offView = (st) => {
    if (!st.addresses.length) return [h("p", {}, "This PC is on no home network now, so a phone could not reach it.")];
    if (!st.addresses.includes(picked)) picked = st.addresses.length > 1 ? "" : st.addresses[0];
    const which = h("select", { class: "select", on: { change: () => { picked = which.value; } } }, st.addresses.length > 1 ? h("option", { value: "" }, "Choose") : null, st.addresses.map((a) => h("option", { value: a }, a)));
    which.value = picked;
    return [
      st.addresses.length > 1 ? h("label", { class: "field" }, h("span", { class: "label" }, "This PC has several addresses. Choose the home Wi-Fi's: often one that starts 192.168. A VPN's or a virtual machine's address is not it."), which) : null,
      h("p", { class: "small muted" }, "Only for your home Wi-Fi: turn it on at home. Windows may ask whether Python may use the network: allow private networks. What passes is not encrypted beyond the Wi-Fi's own password."),
      h("div", {}, button("Turn on", { kind: "primary", onClick: () => {
        if (picked) press("on", { address: picked });
        else problem.textContent = "Choose the address first.";
      } })),
    ];
  };

  const onView = (st) => [
    h("div", {}, h("div", { class: "small muted" }, "1. On the phone, on the same Wi-Fi, open"), h("div", { class: "ph-url" }, st.url)),
    h("div", {}, h("div", { class: "small muted" }, st.code ? "2. Enter this code there" : "To pair a phone, press New code."),
      st.code ? [h("div", { class: "ph-code" }, `${st.code.code.slice(0, 3)} ${st.code.code.slice(3)}`),
        h("div", { class: "small faint" }, `For one phone, for ${minutes(st)} more.`)]
        : null),
    h("div", { class: "row wrap" }, button("New code", { small: true, onClick: () => press("code") })),
    h("div", {}, h("div", { class: "small muted" }, st.phones.length ? "Paired" : "No phone is paired yet."),
      st.phones.map((p) => h("div", { class: "ph-row" },
        h("div", {}, h("b", {}, p.name), h("div", { class: "small faint" }, `paired ${fmt.datetime(p.paired)}, last seen ${fmt.datetime(p.last)}`)),
        h("span", { class: "spacer" }),
        button("Remove", { small: true, onClick: () => press("remove", { id: p.id }) })))),
    h("p", { class: "small muted" }, "It stays on until you turn it off, close the desk, or the PC sleeps or leaves this network. Then every phone has to be paired again."),
    h("div", {}, button("Turn off", { onClick: () => press("off") })),
  ];

  const minutes = (st) => { const m = Math.max(1, Math.ceil(st.code.seconds / 60)); return m === 1 ? "1 minute" : `${m} minutes`; };

  function draw(got) {
    const st = { ...got, addresses: arr(got.addresses), phones: arr(got.phones) };
    const now = JSON.stringify([st.on, st.url, st.addresses, st.code && [st.code.code, minutes(st)], st.said,
      st.phones.map((p) => [p.id, fmt.datetime(p.last)])]);
    if (now === sig) return;
    sig = now;
    const held = body.contains(document.activeElement) ? document.activeElement.textContent : null;
    add(clear(body), h("p", {}, WHAT), st.said ? h("div", { class: "banner amber", attrs: { role: "status" } }, st.said) : null,
      st.on ? onView(st) : offView(st));
    if (held) { const again = [...body.querySelectorAll("button, select")].find((b) => b.textContent === held); if (again) again.focus(); }
  }

  const read = async () => {
    if (busy) return;
    const mine = ++seq;
    try {
      const st = await api.phone();
      if (open && mine === seq) draw(st);
    } catch (e) {
      if (!open || mine !== seq) return;
      sig = "";
      add(clear(body), h("p", { class: "red" }, errorText(e)));
    }
  };

  const timer = setInterval(read, 2000);
  modal({ title: "Review from your phone", body: [body, problem], onClose: () => { open = false; clearInterval(timer); } });
  read();
}
