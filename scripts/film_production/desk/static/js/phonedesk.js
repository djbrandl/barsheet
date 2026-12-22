// barsheet: "Review from your phone" on Waiting on you: the dialog that turns phone review on and off, shows the address and
// the code, and lists the paired phones. The server decides everything (desk/phone.py); while the dialog is open it reads
// the state every two seconds, so a phone that pairs shows up. The phone's own page is phone.js.

import { api } from "./api.js";
import { h, add, clear, fmt, button, modal, spinner, errorText, refusalWords } from "./ui.js";

const WHAT = "A phone you pair can watch the takes that wait on you, approve or reject them, undo that for a few minutes, and leave notes. It reaches nothing else: no run, no spending, no form, no conversation, no other file.";
const li = (t) => h("li", {}, t);
const firewallHelp = () => h("details", { class: "small" }, h("summary", {}, "Windows' question, and a phone that cannot connect"),
  h("p", { class: "muted" }, "The first time, Windows may ask whether Python may use the network. Allow it for private networks only. That leaves a rule of Windows' own: it stays after Turn off, and it is for every program that runs with this Python and every port, not only for this one."),
  h("p", { class: "muted" }, "Cancel leaves a rule too, one that blocks. The phone then never connects, and Windows does not ask again."),
  h("p", { class: "muted" }, "To change or remove either: open Windows Security, Firewall & network protection, Allow an app through firewall, Change settings. Tick Private on each line named Python to allow it, or choose the line and press Remove. After Remove, Windows asks again the next time you turn this on."),
  h("p", { class: "muted" }, "When a phone cannot connect, look at these:"),
  h("ul", { class: "muted" }, li("It is on the same Wi-Fi: not the guest network, not mobile data, no VPN on."), li("The address is typed as shown here, with http:// and the number after the colon."), li("Python is ticked under Private in the list above."), li("Windows calls this network private: Settings, Network & internet, the network's properties.")));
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
  const firewall = firewallHelp(); // one for the dialog's life, so it stays open while the rest is drawn again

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
    const home = st.addresses.find((a) => a.home); // the server tells the home network's, or that it cannot be told
    if (home) picked = home.address;
    else if (!st.addresses.some((a) => a.address === picked)) picked = "";
    const which = h("select", { class: "select", on: { change: () => { picked = which.value; } } }, h("option", { value: "" }, "Choose"),
      st.addresses.map((a) => h("option", { value: a.address }, `${a.adapter || "Adapter not known"}: ${a.address}`)));
    which.value = picked;
    return [
      home ? h("p", {}, `This PC is on your home network through its ${home.adapter} connection.`)
        : h("label", { class: "field" }, h("span", { class: "label" }, "Which of these is your home network cannot be told from here. Choose the one your phone's Wi-Fi is on, or leave it off."), which),
      h("p", { class: "small muted" }, "Turn it on only at home, on your own Wi-Fi. Anyone who has that Wi-Fi's password could read what the phone and this PC send each other. Activity says which verdicts and notes came from a phone, and from which one."),
      firewall,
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
        h("div", {}, h("b", {}, p.name), h("div", { class: "small faint" }, `paired ${fmt.datetime(p.paired)}, last seen ${fmt.datetime(p.last)}`),
          p.other ? h("div", { class: "small red" }, `Another address, ${p.other.address}, tried this phone's key on ${fmt.datetime(p.other.at)} and was refused. If the phone was given a new address by the Wi-Fi, pair it again; either way, Remove this one.`) : null),
        h("span", { class: "spacer" }),
        button("Remove", { small: true, onClick: () => press("remove", { id: p.id }) })))),
    h("p", { class: "small muted" }, "It stays on until you turn it off or close the desk. It turns itself off when the PC sleeps for more than a few seconds, joins another network, or is off this one for half a minute. Then every phone has to be paired again."),
    firewall,
    h("div", {}, button("Turn off", { onClick: () => press("off") })),
  ];

  const minutes = (st) => { const m = Math.max(1, Math.ceil(st.code.seconds / 60)); return m === 1 ? "1 minute" : `${m} minutes`; };

  function draw(got) {
    const st = { ...got, addresses: arr(got.addresses), phones: arr(got.phones) };
    const now = JSON.stringify([st.on, st.url, st.addresses, st.code && [st.code.code, minutes(st)], st.said,
      st.phones.map((p) => [p.id, fmt.datetime(p.last), p.other])]);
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
