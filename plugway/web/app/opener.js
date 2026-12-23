// A socket on the board grows into its details and folds back into its place.
// Everything can be interrupted: each move starts from where things are at that moment.
import { h } from "./ui.js";
import { calm, CLOSE, OPEN, SETTLE } from "./motion.js";

const REST = { transform: "translate(0px, 0px) scale(1)", clipPath: "inset(0px 0px 0px 0px round 12px)" };

// tileFor(slug) → {cell, plate} on the board; view(slug) → {el, sock, destroy}; onclose() when the person closes it.
export function createOpener({ tileFor, tileAt, view, onclose }) {
  let phase = "closed";
  let slug = null;
  let shown = null;
  let moves = [];

  const scroller = h("div", { class: "opened-scroll" });
  const cover = h("div", { class: "opened-cover", "aria-hidden": "true" });
  const flyer = h("div", { class: "opened-flyer", "aria-hidden": "true" });
  const panel = h("div", { class: "opened-panel" }, scroller, cover, flyer);
  const dialog = h("dialog", { class: "opened", tabindex: "-1" }, panel);

  dialog.addEventListener("cancel", (e) => {
    if (e.target !== dialog) return;
    e.preventDefault();
    onclose();
  });
  dialog.addEventListener("close", (e) => { if (e.target === dialog && phase !== "closed") finish(); });
  dialog.addEventListener("pointerdown", (e) => {
    if (e.target !== dialog && phase !== "closing") return;
    const again = phase === "closing" && tileAt(e.clientX, e.clientY);
    if (again) location.hash = `#/app/${again}`;
    else if (e.target === dialog && phase === "open") onclose();
  });
  // While it folds back nothing inside can be used, but Enter opens it again at once.
  dialog.addEventListener("keydown", (e) => {
    if (phase !== "closing" || !["Enter", " "].includes(e.key)) return;
    e.preventDefault();
    location.hash = `#/app/${slug}`;
  });

  function fill(next) {
    shown?.destroy();
    slug = next;
    shown = view(next);
    scroller.replaceChildren(shown.el);
    scroller.scrollTop = 0;
    dialog.setAttribute("aria-label", shown.name);
  }

  // Where the panel, cut to the tile's rectangle, and the flying Sock have to be to lie exactly over the tile.
  function atTile() {
    const tile = tileFor(slug);
    const home = panelRect();
    if (!tile) return null;
    const cell = tile.cell.getBoundingClientRect();
    const plate = tile.plate.getBoundingClientRect();
    const sock = sockRect(home);
    const dx = cell.x + cell.width / 2 - (home.x + home.width / 2);
    const dy = cell.y + cell.height / 2 - (home.y + home.height / 2);
    const v = Math.max(0, (home.height - cell.height) / 2);
    const u = Math.max(0, (home.width - cell.width) / 2);
    return {
      panel: { transform: `translate(${dx}px, ${dy}px) scale(1)`, clipPath: `inset(${v}px ${u}px ${v}px ${u}px round 2px)` },
      sock: {
        transform: `translate(${plate.x - dx - home.x - sock.x}px, ${plate.y - dy - home.y - sock.y}px) scale(${plate.width / sock.width})`,
      },
    };
  }

  const panelRect = () => ({
    x: panel.offsetLeft, y: panel.offsetTop, width: panel.offsetWidth, height: panel.offsetHeight,
  });

  // Measured relative to the panel; both move together, so its current transform cancels out.
  function sockRect() {
    const outer = panel.getBoundingClientRect();
    const r = shown.sock.getBoundingClientRect();
    return { x: r.x - outer.x, y: r.y - outer.y, width: r.width };
  }

  function dressCover() {
    const tile = tileFor(slug);
    if (!tile) return;
    const { width, height } = tile.cell.getBoundingClientRect();
    const copy = tile.cell.cloneNode(true);
    copy.removeAttribute("style");
    copy.classList.remove("is-open");
    copy.style.width = `${width}px`;
    copy.style.height = `${height}px`;
    copy.querySelectorAll("a, button").forEach((el) => { el.tabIndex = -1; });
    cover.replaceChildren(copy);
    copy.querySelector(".sock").style.visibility = "hidden";
    const at = sockRect();
    flyer.replaceChildren(shown.sock.cloneNode(true));
    flyer.style.left = `${at.x}px`;
    flyer.style.top = `${at.y}px`;
  }

  const now = (el) => {
    const c = getComputedStyle(el);
    return { transform: c.transform === "none" ? "translate(0px, 0px) scale(1)" : c.transform, clipPath: c.clipPath === "none" ? REST.clipPath : c.clipPath, opacity: c.opacity };
  };

  function stop() {
    moves.forEach((m) => m.cancel());
    moves = [];
  }

  function move(el, from, to, timing) {
    const m = el.animate([from, to], { fill: "both", ...timing });
    moves.push(m);
    return m;
  }

  function open(next) {
    if (phase === "open") {
      if (next !== slug) step(next);
      return;
    }
    if (phase === "closing" && next !== slug) finish();
    const resuming = phase === "closing";
    scroller.inert = false;
    if (!resuming) {
      dialog.classList.remove("leaving");
      if (!dialog.isConnected) document.body.append(dialog);
      fill(next);
      dialog.showModal();
      dressCover();
    }
    phase = "open";
    if (resuming) scroller.querySelector("button")?.focus({ preventScroll: true });
    dialog.classList.remove("leaving");
    tileFor(slug)?.cell.classList.add("is-open");
    push(slug);
    if (calm() || !tileFor(slug)) return rest(resuming);

    const start = resuming
      ? { panel: now(panel), sock: now(flyer), cover: now(cover).opacity }
      : { ...atTile(), cover: 1 };
    stop();
    dialog.classList.add("moving");
    move(cover, { opacity: start.cover }, { opacity: 0 }, { delay: resuming ? 0 : 90, duration: 190, easing: "ease-out" });
    move(flyer, { transform: start.sock.transform }, { transform: REST.transform }, OPEN);
    if (!resuming) arrive();
    const { transform, clipPath } = start.panel;
    move(panel, { transform, clipPath }, REST, OPEN).onfinish = () => rest(false);
    return undefined;
  }

  function arrive() {
    [...scroller.querySelectorAll("[data-line]")].slice(0, 11).forEach((el, i) => {
      el.animate(
        [{ opacity: 0, translate: "0 12px" }, { opacity: 1, translate: "0 0" }],
        { delay: 130 + i * 32, duration: 320, easing: SETTLE, fill: "backwards" },
      );
    });
  }

  function rest() {
    stop();
    dialog.classList.remove("moving");
  }

  function close() {
    if (phase !== "open") return;
    phase = "closing";
    scroller.inert = true;
    dialog.focus({ preventScroll: true });
    dialog.classList.add("leaving");
    push(null);
    const target = !calm() && tileFor(slug) && atTile();
    if (!target) return finish();
    const from = { panel: now(panel), sock: now(flyer), cover: dialog.classList.contains("moving") ? now(cover).opacity : 0 };
    if (!dialog.classList.contains("moving")) {
      dressCover();
      from.sock = { transform: REST.transform };
    }
    stop();
    dialog.classList.add("moving");
    move(cover, { opacity: from.cover }, { opacity: 1 }, { duration: 170, easing: "ease-out" });
    move(flyer, { transform: from.sock.transform }, target.sock, CLOSE);
    move(panel, { transform: from.panel.transform, clipPath: from.panel.clipPath }, target.panel, CLOSE).onfinish = finish;
    return undefined;
  }

  function finish() {
    phase = "closed";
    stop();
    dialog.classList.remove("moving", "leaving");
    if (dialog.open) dialog.close();
    const tile = tileFor(slug);
    tile?.cell.classList.remove("is-open");
    push(null);
    shown?.destroy();
    shown = null;
    scroller.replaceChildren();
    tile?.cell.querySelector("a")?.focus({ preventScroll: true });
  }

  function step(next) {
    tileFor(slug)?.cell.classList.remove("is-open");
    rest();
    fill(next);
    tileFor(next)?.cell.classList.add("is-open");
    push(next);
    if (!calm()) arrive();
  }

  // Neighbours make room, less with distance.
  function push(from) {
    const cells = [...document.querySelectorAll(".board .cell")];
    const centre = from && !calm() && tileFor(from)?.cell;
    if (!centre) return cells.forEach((c) => { c.style.translate = ""; });
    const x = centre.offsetLeft;
    const y = centre.offsetTop;
    for (const c of cells) {
      const dx = c.offsetLeft - x;
      const dy = c.offsetTop - y;
      const far = Math.hypot(dx, dy);
      if (!far) continue;
      const by = 34 * Math.exp(-far / 260);
      c.style.translate = `${((dx / far) * by).toFixed(1)}px ${((dy / far) * by).toFixed(1)}px`;
    }
    return undefined;
  }

  return {
    open, close,
    get slug() { return phase === "open" ? slug : null; },
    get closing() { return phase === "closing"; },
    destroy() {
      if (phase !== "closed") finish();
      dialog.remove();
    },
  };
}
