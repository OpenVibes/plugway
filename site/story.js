// Joins the page and the scene: the scroll position goes in, words, numbers and switches come out.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ramp = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };

const APPS = [
  ["Recipes", "#ff9db0", 0], ["Garden", "#8bd450", 0], ["Ledger", "#ffe14d", 1], ["Trips", "#9adcf0", 0], ["Library", "#e3a868", 0],
  ["Photos", "#b79cff", 0], ["Chores", "#22c7b8", 0], ["Weather", "#4c8dff", 0], ["Postbox", "#ff8fd0", 1], ["Workbench", "#ff7a45", 2],
].map(([name, color, rule]) => ({ name, color, rule }));
const AGENTS = ["Claude Code", "Codex", "Gemini CLI", "Antigravity", "OpenCode"];
// when each text is there: it comes, stays, goes (in the scene's own measure)
const WHEN = [[0.72, 0.98, 1.68, 1.9], [2.28, 2.5, 2.82, 3.02], [3.2, 3.42, 4.2, 4.4], [4.55, 4.82, 5.22, 5.4], [5.42, 5.66, 6.08, 6.24], [6.26, 6.5, 6.84, 7.0]];
const LENGTH = 7.85, SCREENS = 7.6;    // the story in the scene's measure, and in screens of scrolling
const REST = { top: 0, tangle: 1.25, plug: 2.72, sleep: 3.9, inside: 5.02, rules: 5.85, log: 6.6 };

export async function startStory(TOKENS) {
  const story = $(".story"), stage = $(".stage"), hero = $(".hero"), h1 = $("h1"), foot = $(".hero-foot"), steps = $$(".step"), ivory = $(".ivory");
  const count = $("[data-count]"), now = $("[data-now]"), rockers = $(".rockers"), root = document.documentElement;
  const [{ createScene }] = await Promise.all([import("./scene/scene.js"), document.fonts.load('760 40px "Archivo"'), document.fonts.load('640 40px "Archivo"')]);
  const scene = await createScene({ canvas: $("#scene"), apps: APPS, agents: AGENTS });
  const direct = TOKENS.apps.reduce((a, b) => a + b, 0), number = new Intl.NumberFormat("en-US");

  const buttons = APPS.map((a, i) => {
    const b = Object.assign(document.createElement("button"), { type: "button" });
    b.setAttribute("aria-pressed", "true"); b.setAttribute("aria-label", `Socket ${i + 1}`);
    b.addEventListener("click", () => b.setAttribute("aria-pressed", String(scene.toggle(i))));
    rockers.append(b); return b;
  });

  let screenH = 1, top = 0;
  function measure() {
    const w = stage.clientWidth, h = stage.clientHeight, s = stage.getBoundingClientRect(), keep = hero.style.transform;
    screenH = h; top = story.offsetTop;
    hero.style.transform = "none";
    const head = h1.getBoundingClientRect(), wide = Math.max(...[...h1.children].map((l) => l.getBoundingClientRect().right)), last = h1.lastElementChild.getBoundingClientRect(), copy = foot.getBoundingClientRect();
    hero.style.transform = keep;
    const layout = h < 520 && w > h ? "low" : w / h < 0.95 || w < 700 ? "tall" : "wide", y = (v) => (v - s.top) / h, x = (v) => (v - s.left) / w;
    const board = layout === "low" ? [x(Math.max(wide, copy.right)) + 0.075, 0.06, 1.0, 0.94] : layout === "tall" ? [-0.02, 0.09, 1.0, y(head.top) - 0.03] : [0.1, 0.085, 0.92, y(head.top) - 0.025];
    const size = last.height;
    scene.resize(w, h, layout, { board, plug: { x: last.right - s.left + size * 0.12, y: last.top - s.top + size * (layout === "tall" ? 0.7 : 0.62) } });
    root.dataset.layout = layout;
  }

  const show = (el, o, t) => { el.style.opacity = o.toFixed(3); el.style.transform = t; el.style.visibility = o < 0.005 ? "hidden" : "visible"; };
  let said = "", counted = "", usable = false;
  scene.onFrame = (u, s) => {
    const leave = ramp(0.1, 0.55, u), late = root.dataset.layout === "tall" ? 0.2 : 0;   // on a phone the plug comes past this text
    show(hero, 1 - leave, `translateY(${(-u * 34).toFixed(2)}vh)`);
    steps.forEach((el, k) => { const [a, b, c, d] = WHEN[k], i = ramp(a, b, u), o = ramp(c - (k ? 0 : late), d - (k ? 0 : late), u); show(el, i * (1 - o), `translateY(${((1 - i) * 60 - o * 60).toFixed(1)}px)`); el.classList.toggle("here", i * (1 - o) > 0.6); });
    // each app that goes into the board takes its own tool list off the pile
    const left = TOKENS.apps.reduce((sum, n, i) => sum + n * (s.plugged[i] > 0.9 ? 0 : 1), 0), text = number.format(left ? Math.max(left, TOKENS.through) : TOKENS.through);
    if (text !== counted) { counted = text; count.textContent = u < 1.6 ? number.format(direct) : text; }
    const word = s.ringing ? "waking" : s.awake ? (u < 3.86 ? "on, answering" : "on") : "asleep";
    if (word !== said) { said = word; now.textContent = word; now.parentElement.dataset.now = word; }
    ivory.style.opacity = ramp(7.5, 7.68, u).toFixed(3);
    const can = u < 0.12; if (can !== usable) { usable = can; rockers.classList.toggle("here", can); }
    if (can) buttons.forEach((b, i) => { const r = scene.rockerBox(i); b.style.transform = `translate(${r.x.toFixed(1)}px, ${r.y.toFixed(1)}px)`; b.style.width = `${r.w.toFixed(1)}px`; b.style.height = `${r.h.toFixed(1)}px`; });
  };

  const at = (y) => ((y - top) / screenH) * (LENGTH / SCREENS);
  measure(); scene.setScroll(at(scrollY), true);
  new ResizeObserver(() => { measure(); scene.setScroll(at(scrollY)); }).observe(stage);
  addEventListener("pointermove", (e) => { const s = stage.getBoundingClientRect(); scene.pointer(e.clientX - s.left, e.clientY - s.top, e.pointerType !== "touch" && e.clientY < s.bottom); }, { passive: true });
  addEventListener("pointerdown", (e) => { if (e.pointerType !== "touch") return; const s = stage.getBoundingClientRect(); scene.pointer(e.clientX - s.left, e.clientY - s.top, true); }, { passive: true });
  document.documentElement.addEventListener("pointerleave", () => scene.pointer(0, 0, false));

  let near = true;
  const run = () => (near && !document.hidden ? scene.start() : scene.stop());
  new IntersectionObserver(([e]) => { near = e.isIntersecting; run(); }).observe(stage);
  document.addEventListener("visibilitychange", run); run();
  requestAnimationFrame(() => root.classList.add("ready"));

  return {
    scene,
    scroll: (y) => scene.setScroll(at(y)),
    dark: (y) => at(y) < 7.6,
    answer: (a, line) => scene.answer(a, line),
    get places() { return Object.fromEntries(Object.entries(REST).map(([k, v]) => [k, top + (v * SCREENS / LENGTH) * screenH])); },
  };
}
