// The six tools: a board of sleeping sockets. One wakes, grows from where it sits and pushes the others to the side.
const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** A spring as a CSS easing. */
function spring(bounce, steps = 40) {
  const z = 1 - bounce, w = 9.5, wd = w * Math.sqrt(1 - z * z) || 1e-6, pts = [];
  for (let i = 0; i <= steps; i++) { const t = i / steps; pts.push((1 - Math.exp(-z * w * t) * (Math.cos(wd * t) + ((z * w) / wd) * Math.sin(wd * t))).toFixed(4)); }
  pts[steps] = "1";
  return `linear(${pts.join()})`;
}
const can = CSS.supports("transition-timing-function", "linear(0, 1)");
const OPEN = can ? spring(0.18) : "cubic-bezier(.2,1.1,.3,1)", CLOSE = can ? spring(0) : "cubic-bezier(.2,.8,.2,1)";

export function startTools() {
  const board = document.querySelector(".board"), tools = [...board.children];
  let open = null;

  function change(next) {
    const before = tools.map((t) => ({ box: t.getBoundingClientRect(), plate: t.querySelector(".plate").getBoundingClientRect() }));
    const closing = !next, was = open; open = next;
    tools.forEach((t) => t.getAnimations({ subtree: true }).forEach((a) => { if (!(a instanceof CSSTransition)) a.cancel(); }));
    board.classList.toggle("open", !!next);
    tools.forEach((t) => { const on = t === next; t.classList.toggle("on", on); t.querySelector(".head").setAttribute("aria-expanded", String(on)); });
    if (calm.matches) return;
    const from = tools.indexOf(next || was), move = { duration: closing ? 460 : 720, easing: closing ? CLOSE : OPEN };
    tools.forEach((t, i) => {
      const a = before[i], b = t.getBoundingClientRect(), plate = t.querySelector(".plate"), delay = t === next ? 0 : Math.min(4, Math.abs(i - from)) * 18;
      t.animate([{ transform: `translate(${a.box.left - b.left}px, ${a.box.top - b.top}px)` }, { transform: "none" }], { ...move, delay, fill: "backwards" });
      const rect = (r) => `inset(0 ${Math.max(0, b.width - r.width)}px ${Math.max(0, b.height - r.height)}px 0 round 18px)`;
      if (a.plate.width < b.width - 1 || a.plate.height < b.height - 1) plate.animate([{ transform: `scale(${a.plate.width / b.width}, ${a.plate.height / b.height})` }, { transform: "none" }], { ...move, delay, fill: "backwards" });
      else if (a.plate.width > b.width + 1) plate.animate([{ transform: `scale(${a.plate.width / b.width}, ${a.plate.height / b.height})` }, { transform: "none" }], { ...move, delay, fill: "backwards" });
      if (t === next) {
        const d = t.querySelector(".detail");
        d.animate([{ clipPath: rect({ width: a.box.width, height: Math.max(0, a.box.height - 100) }) }, { clipPath: "inset(0 0 0 0 round 18px)" }], move);
        d.querySelectorAll("p, .talk > div").forEach((el, k) => el.animate([{ opacity: 0, transform: "translateY(22px)" }, { opacity: 1, transform: "none" }], { duration: 460, delay: 130 + k * 45, easing: CLOSE, fill: "backwards" }));
      }
    });
  }

  tools.forEach((t, i) => {
    t.querySelector(".head").addEventListener("click", () => change(open === t ? null : t));
    t.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && open) { e.preventDefault(); const back = open; change(null); back.querySelector(".head").focus({ preventScroll: true }); }
      const d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
      if (d && e.target.closest(".head")) { e.preventDefault(); const n = tools[(i + d + tools.length) % tools.length]; if (open) change(n); n.querySelector(".head").focus({ preventScroll: true }); }
    });
  });
  const wanted = tools.find((t) => "#" + t.id === location.hash);
  if (wanted) change(wanted);
}
