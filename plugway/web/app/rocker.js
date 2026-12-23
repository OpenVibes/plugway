// The rocker switch: tips at once, shows it is waiting, and tips back with the reason when refused.
import { h, toast } from "./ui.js";

export function rocker({ label, on, waiting = false, big = false, disabled = false, toggle }) {
  let confirmed = on;
  let want = on;
  let sending = false;
  let latest = { on, waiting, disabled };

  const el = h("button", {
    type: "button", role: "switch", class: `rocker ${big ? "big" : ""}`, "aria-label": label, onclick: flip,
  }, h("span", { class: "rocker-body" },
    h("span", { class: "half off" }, h("i", { class: "mark-o" })),
    h("span", { class: "half on" }, h("i", { class: "rocker-lamp" }))));

  function draw(isOn, isWaiting) {
    el.setAttribute("aria-checked", String(isOn));
    el.setAttribute("aria-busy", String(isWaiting));
  }

  function settle() {
    confirmed = want = latest.on;
    el.disabled = latest.disabled;
    draw(latest.on, latest.waiting);
  }

  async function flip() {
    want = !want;
    draw(want, true);
    if (sending) return;
    sending = true;
    try {
      let sent;
      do {
        sent = want;
        const answer = await toggle(sent);
        if (answer === "cancelled") break;
      } while (sent !== want);
    } catch (error) {
      latest.on = confirmed;
      toast(error.message, "bad");
    }
    sending = false;
    settle();
  }

  // The state the server reports. While a request is out it is only remembered.
  el.set = (next) => {
    latest = { waiting: false, disabled: false, ...next };
    if (!sending) settle();
  };
  settle();
  return el;
}
