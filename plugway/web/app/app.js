// Start-up and the router. Every page has its own address after the #.
import * as api from "./api.js";
import { failed, h, sheet } from "./ui.js";
import { loadAll, setPending, startEvents, state, stopEvents } from "./store.js";
import { mountShell } from "./shell.js";
import { openJump } from "./cmdk.js";

const main = document.getElementById("main");
const top = document.getElementById("top");

const ROUTES = {
  "": () => import("./pages/sockets.js"),
  app: () => import("./pages/app.js"),
  sets: () => import("./pages/sets.js"),
  tools: () => import("./pages/tools.js"),
  agents: () => import("./pages/agents.js"),
  approvals: () => import("./pages/approvals.js"),
  log: () => import("./pages/log.js"),
  instructions: () => import("./pages/instructions.js"),
  import: () => import("./pages/import.js"),
  activity: () => import("./pages/activity.js"),
  settings: () => import("./pages/settings.js"),
  trash: () => import("./pages/trash.js"),
};

let page = null;
let shell = null;
let visit = 0;

function parse() {
  const [path, search = ""] = location.hash.replace(/^#\/?/, "").split("?");
  const [name = "", ...args] = path.split("/").map(decode);
  return { name, args, query: new URLSearchParams(search) };
}

function decode(part) {
  try { return decodeURIComponent(part); } catch { return part; }
}

async function route() {
  if (!state.me) return;
  const at = parse();
  shell.mark(at.name === "app" ? "" : at.name);
  if (page?.update?.(at)) return;
  const mine = ++visit;
  leave();
  if (!ROUTES[at.name]) return void location.replace("#/");
  try {
    const { mount } = await ROUTES[at.name]();
    if (mine !== visit) return;
    const root = h("div", { class: `page page-${at.name || "sockets"}` });
    main.replaceChildren(root);
    page = mount(root, at) ?? {};
    page.update ??= () => false;
    const title = root.dataset.title ?? root.querySelector("h1")?.textContent;
    shell.title(title);
    scrollTo(0, 0);
    if (document.activeElement === document.body) main.focus({ preventScroll: true });
  } catch (error) {
    main.replaceChildren(failed(error, () => location.reload()));
    throw error;
  }
}

function leave() {
  page?.destroy?.();
  page = null;
  document.querySelectorAll("dialog.sheet").forEach((d) => d.close());
}

async function signedOut() {
  if (!state.me && main.childElementCount) return;
  state.me = null;
  visit++;
  stopEvents();
  leave();
  setPending(0);
  shell = null;
  top.replaceChildren();
  const { mount } = await import("./pages/auth.js");
  main.replaceChildren();
  mount(main, start);
}

async function start() {
  main.replaceChildren();
  let user;
  try {
    ({ user } = await api.get("/auth/me"));
  } catch (error) {
    if (error.status === 401) return signedOut();
    return void main.replaceChildren(failed(error, start));
  }
  try {
    await loadAll();
  } catch (error) {
    if (error.status !== 401) return void main.replaceChildren(failed(error, start));
    return signedOut();
  }
  state.me = user;
  shell = mountShell(top, { signedOut });
  startEvents();
  return route();
}

function shortcuts() {
  const keys = [["⌘K or Ctrl K", "Jump to an app, a tool, a set or a page"], ["Space", "Flip the rocker that has the focus"],
    ["← ↑ ↓ →", "Move between sockets"], ["← →", "Previous or next app, while one is open"],
    ["A / D", "On Approvals: allow once, deny"], ["Esc", "Close"], ["?", "This list"]];
  sheet({
    title: "Keyboard",
    body: h("dl", { class: "keys" }, keys.map(([k, what]) => [h("dt", {}, h("kbd", {}, k)), h("dd", {}, what)])),
  });
}

document.addEventListener("keydown", (e) => {
  if (!state.me || e.defaultPrevented) return;
  if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "k") {
    e.preventDefault();
    openJump();
  } else if (e.key === "?" && !e.target.closest("input, textarea, select, dialog")) {
    shortcuts();
  }
});
window.addEventListener("hashchange", route);
window.addEventListener("signed-out", () => { if (state.me) signedOut(); });
start();
