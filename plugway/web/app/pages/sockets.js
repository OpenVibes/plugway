// Home: the extension board. One cell per app, never reshuffled; a cell opens into the app's page.
import { h, s } from "../ui.js";
import { appBySlug, follow, state } from "../store.js";
import { num, stateWords } from "../format.js";
import { sock } from "../sock.js";
import { appRocker } from "../power.js";
import { createOpener } from "../opener.js";
import { appView } from "../appview.js";
import { openPlugIn } from "../plugin.js";
import { firstSteps } from "../firststeps.js";

const FILTERS = [
  ["all", "All", () => true],
  ["on", "On", (a) => a.state === "on" || a.state === "waking"],
  ["asleep", "Asleep", (a) => a.state === "asleep"],
  ["off", "Off", (a) => a.state === "off" || a.state === "disconnected"],
  ["trouble", "Trouble", (a) => a.state === "down"],
];

let filter = "all";

export function mount(root, at) {
  root.dataset.title = "Sockets";
  const cells = new Map();
  const headline = h("h1", { class: "headline" });
  const steps = firstSteps();
  const filters = h("div", { class: "filters", role: "group", "aria-label": "Show" });
  const plugIn = h("button", { type: "button", class: "cell empty-cell", onclick: () => openPlugIn() },
    sock("disconnected", { size: 78, color: "#000" }), h("strong", {}, "Plug in an app"));
  const board = h("div", { class: "board", onkeydown: arrows }, plugIn);
  root.append(headline, steps.el, filters, h("div", { class: "board-wrap" }, cable(), board));

  function cell(app) {
    const face = sock(app.state, { size: 78, color: app.color, blinks: true });
    const words = h("span", { class: "state" });
    const name = h("strong", {});
    const link = h("a", { href: `#/app/${app.slug}`, onclick: (e) => { if (returning) { e.preventDefault(); reopen(app.slug); } } }, face, name, words);
    const power = appRocker(app);
    const el = h("div", { class: "cell", "data-slug": app.slug }, link, power);
    tilt(el, face);
    const draw = (a) => {
      face.dataset.state = a.state;
      el.dataset.state = a.state;
      name.textContent = a.name;
      words.textContent = stateWords(a);
      power.update(a);
      el.classList.toggle("sunk", !FILTERS.find(([id]) => id === filter)[2](a));
    };
    draw(app);
    return { cell: el, plate: face, draw };
  }

  function drawAll() {
    const keep = new Set(state.apps.map((a) => a.slug));
    for (const [slug, c] of cells) if (!keep.has(slug)) { c.cell.remove(); cells.delete(slug); }
    state.apps.forEach((app, i) => {
      if (cells.has(app.slug)) cells.get(app.slug).draw(app);
      else cells.set(app.slug, cell(app));
      const el = cells.get(app.slug).cell;
      if (board.children[i] !== el) board.insertBefore(el, board.children[i] ?? plugIn);
    });
    drawWords();
  }

  function drawWords() {
    const { apps, totals } = state;
    const on = apps.filter((a) => a.state === "on" || a.state === "waking").length;
    const some = apps.length > 0;
    headline.textContent = some
      ? `${num(apps.length)} ${apps.length === 1 ? "app" : "apps"}, ${on ? num(on) : "none"} awake. Your agents start with ${num(totals.tokens_through)} tokens instead of ${num(totals.tokens_direct)}.`
      : "Nothing is plugged in yet.";
    filters.hidden = !some;
    filters.replaceChildren(...FILTERS.map(([id, label, test]) => h("button", {
      type: "button", "aria-pressed": String(filter === id),
      onclick: () => { filter = id; drawAll(); filters.querySelector("[aria-pressed=true]").focus(); },
    }, label, h("span", {}, num(apps.filter(test).length)))));
    steps.draw();
  }

  // ---- opening and closing, with the address kept in step ----

  let direct = false; // the entry before this one in the history is the bare board
  let returning = false;
  let wanted = null;

  const opener = createOpener({
    tileFor: (slug) => cells.get(slug),
    tileAt: (x, y) => [...cells].find(([, c]) => {
      const r = c.cell.getBoundingClientRect();
      return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
    })?.[0],
    view: (slug) => appView(slug, { onclose: closeOpened, onstep: step }),
    onclose: closeOpened,
  });

  function closeOpened() {
    if (!opener.slug) return;
    opener.close();
    wanted = null;
    if (direct) {
      // Going back is asynchronous; a click that lands before it finishes is remembered in `wanted`.
      returning = true;
      history.back();
    } else {
      location.hash = "#/";
    }
  }

  function reopen(slug) {
    wanted = slug;
    opener.open(slug);
  }

  function step(by) {
    const slugs = state.apps.map((a) => a.slug);
    const next = slugs[(slugs.indexOf(opener.slug) + by + slugs.length) % slugs.length];
    history.replaceState(null, "", `#/app/${encodeURIComponent(next)}`);
    opener.open(next);
  }

  function update(to) {
    if (to.name === "" && !to.query.has("plug")) {
      const again = returning && wanted;
      returning = false;
      wanted = null;
      if (again) location.hash = `#/app/${again}`;
      else opener.close();
      return true;
    }
    if (to.name === "app" && cells.has(to.args[0])) {
      if (returning) {
        reopen(to.args[0]);
        return true;
      }
      direct = !opener.slug;
      opener.open(to.args[0]);
      return true;
    }
    if (to.name === "" && to.query.has("plug")) {
      opener.close();
      plug();
      return true;
    }
    return false;
  }

  function plug() {
    history.replaceState(null, "", "#/");
    openPlugIn();
  }

  drawAll();
  if (at.query.has("plug")) plug();
  const off = follow({
    apps: drawAll,
    app(app) { cells.get(app.slug)?.draw(app); drawWords(); },
    profiles: steps.draw,
  });
  const minute = setInterval(() => {
    if (!document.hidden) for (const [slug, c] of cells) if (appBySlug(slug)) c.draw(appBySlug(slug));
  }, 15000);

  return { update, destroy() { off(); clearInterval(minute); opener.destroy(); steps.destroy(); } };
}

function arrows(e) {
  const by = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: "up", ArrowDown: "down" }[e.key];
  const from = e.target.closest(".cell");
  if (!by || !from) return;
  const all = [...e.currentTarget.children];
  const columns = all.filter((c) => c.offsetTop === all[0].offsetTop).length;
  const jump = by === "up" ? -columns : by === "down" ? columns : by;
  const to = all[all.indexOf(from) + jump];
  if (!to) return;
  e.preventDefault();
  const rockers = e.target.matches(".rocker") && to.querySelector(".rocker:not(:disabled)");
  (rockers || to.querySelector("a") || to).focus();
}

function tilt(el, face) {
  el.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse") return;
    const r = el.getBoundingClientRect();
    face.style.setProperty("--ry", `${(((e.clientX - r.left) / r.width - 0.5) * 16).toFixed(1)}deg`);
    face.style.setProperty("--rx", `${(((e.clientY - r.top) / r.height - 0.5) * -12).toFixed(1)}deg`);
  });
  el.addEventListener("pointerleave", () => {
    face.style.removeProperty("--rx");
    face.style.removeProperty("--ry");
  });
}

// One copper cable from the bar at the top into the board.
function cable() {
  return s("svg", { class: "cable", width: 34, height: 80, viewBox: "0 0 34 80", "aria-hidden": "true" },
    s("path", { d: "M9 0V34Q9 56 26 56", fill: "none", stroke: "var(--copper)", "stroke-width": 4 }),
    s("rect", { x: 21, y: 49, width: 13, height: 14, rx: 3, fill: "var(--strong-line)" }));
}
