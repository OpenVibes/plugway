// The top bar, the account menu and the thin line that says when the server is out of reach.
import * as api from "./api.js";
import { button, h, icon, run } from "./ui.js";
import { on, retryNow, state } from "./store.js";
import { sock } from "./sock.js";
import { openJump } from "./cmdk.js";

const TABS = [["", "Sockets"], ["sets", "Sets"], ["tools", "Tools"], ["agents", "Agents"], ["log", "Log"]];
const MENU = [["instructions", "Instructions"], ["import", "Import"], ["activity", "Activity"], ["settings", "Settings"], ["trash", "Trash"]];
const offline = document.getElementById("offline");

let ending = () => {};

export function mountShell(root, { signedOut }) {
  ending();
  let pageTitle = "Plugway";
  const face = sock("waking", { size: 30, blinks: true });
  const count = h("span", { class: "count", hidden: true });
  const bell = h("a", { class: "plain bell", href: "#/approvals" }, icon("bell", 20), count);
  const links = new Map();
  const link = (name, label) => {
    const a = h("a", { href: `#/${name}` }, label);
    links.set(name, a);
    return a;
  };

  const menu = h("div", { id: "account", class: "menu", popover: "auto" },
    h("p", { class: "menu-who" }, h("strong", {}, state.me.name || "Signed in"), h("span", {}, state.me.email)),
    h("nav", { "aria-label": "Account", onclick: () => menu.hidePopover() }, MENU.map(([name, label]) => link(name, label))),
    h("button", {
      type: "button",
      onclick: (e) => run(e.currentTarget, async () => {
        await api.post("/auth/logout");
        menu.hidePopover();
        signedOut();
      }),
    }, "Sign out"));

  root.replaceChildren(h("header", { class: "bar" },
    h("a", { class: "brand", href: "#/", "aria-label": "Plugway, to the sockets" }, face, h("span", {}, "Plugway")),
    h("nav", { class: "tabs", "aria-label": "Main" }, TABS.map(([name, label]) => link(name, label))),
    h("div", { class: "bar-end" },
      h("button", { type: "button", class: "plain", "aria-label": "Jump to (Command or Control K)", onclick: () => openJump() }, icon("search", 19)),
      bell,
      h("button", { type: "button", class: "plain", popovertarget: "account", "aria-label": "Account menu" }, icon("person", 20)),
      menu)));

  function title() {
    document.title = `${state.pending ? `(${state.pending}) ` : ""}${pageTitle === "Plugway" ? "" : `${pageTitle} · `}Plugway`;
  }
  function drawPending() {
    count.hidden = !state.pending;
    count.textContent = state.pending > 99 ? "99+" : state.pending;
    bell.setAttribute("aria-label", state.pending ? `Approvals, ${state.pending} waiting` : "Approvals, none waiting");
    title();
  }
  function drawLive() {
    face.dataset.state = state.live;
    const away = state.live === "down";
    offline.hidden = !away;
    if (!away) return;
    const left = Math.max(1, Math.ceil(((state.retryAt ?? 0) - Date.now()) / 1000));
    const text = `Can't reach Plugway. What you see may be old. Trying again in ${left} s.`;
    if (offline.firstChild?.localName === "span") offline.firstChild.textContent = text;
    else offline.replaceChildren(h("span", {}, text), button("Try now", retryNow, "link"));
  }

  const offs = [on("pending", drawPending), on("live", drawLive)];
  const ticking = setInterval(() => { if (state.live === "down") drawLive(); }, 1000);
  ending = () => {
    offs.forEach((off) => off());
    clearInterval(ticking);
    offline.hidden = true;
    ending = () => {};
  };
  window.addEventListener("signed-out", () => ending(), { once: true });
  drawPending();
  drawLive();

  return {
    title(text) {
      pageTitle = text || "Plugway";
      title();
    },
    mark(name) {
      for (const [key, a] of links) {
        if (key === name) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      }
      if (name === "approvals") bell.setAttribute("aria-current", "page");
      else bell.removeAttribute("aria-current");
    },
  };
}
