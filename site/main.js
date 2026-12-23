// Plugway's page. This file starts everything; the 3D story is in story.js, the six tools in tools.js.
import { startTools } from "./tools.js";
import { startStory } from "./story.js";

// What an agent reads at the start, in tokens (characters / 4). Measured on `plugway demo`: ten apps with 75 tools,
// the profile "Everyday". `apps` is what each app costs loaded directly, in the order of the sockets.
export const TOKENS = { through: 899, apps: [658, 398, 542, 484, 451, 428, 349, 326, 466, 530] };

const root = document.documentElement;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const still = () => !root.classList.contains("live");
const calm = matchMedia("(prefers-reduced-motion: reduce)");

// ------------------------------------------------------------------ copy buttons
async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* plain http has no clipboard API */ }
  const t = Object.assign(document.createElement("textarea"), { value: text }); t.style.cssText = "position:fixed;opacity:0";
  document.body.append(t); t.select(); const ok = document.execCommand("copy"); t.remove(); return ok;
}
for (const b of $$(".copy")) b.addEventListener("click", async () => {
  const pre = b.previousElementSibling, ok = await copy(pre.textContent); b.textContent = ok ? "Copied" : "Select it";
  if (!ok) getSelection().selectAllChildren(pre);
  clearTimeout(b.timer); b.timer = setTimeout(() => { b.textContent = "Copy"; }, 1800);
});

// ------------------------------------------------------------------ screens
const tabs = $$('[role="tab"]'), shots = $$(".shot");
function pick(tab, focus) {
  const from = tabs.findIndex((t) => t.getAttribute("aria-selected") === "true"), to = tabs.indexOf(tab);
  tabs.forEach((t) => { const on = t === tab; t.setAttribute("aria-selected", String(on)); t.tabIndex = on ? 0 : -1; });
  shots.forEach((s) => { s.hidden = s.id !== tab.getAttribute("aria-controls"); });
  if (focus) tab.focus();
  if (from === to || calm.matches) return;
  const dir = Math.sign(to - from), shot = shots[to], ease = { duration: 420, easing: "cubic-bezier(.2,.8,.2,1)" };
  $(".web", shot).animate([{ opacity: 0.2, transform: `translateX(${dir * 36}px)` }, { opacity: 1, transform: "none" }], ease);
  $(".phone", shot)?.animate([{ opacity: 0, translate: `${dir * 80}px 0` }, { opacity: 1, translate: "0 0" }], { ...ease, duration: 560 });
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => pick(t));
  t.addEventListener("keydown", (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { e.preventDefault(); pick(tabs[(i + d + tabs.length) % tabs.length], true); } });
});
pick(tabs[0]);

// ------------------------------------------------------------------ the question in the story
const ask = $(".ask"), result = $(".result", ask);
const REPLY = {
  allow: ["Allowed, once.", "Deleted #412 2026-05-09 Bakery on the corner: 15.23 (groceries)."],
  deny: ["Denied. The agent reads:", "NOT DONE: the user said no to Ledger delete_transaction. Don’t try it another way."],
};
const LOGGED = { allow: ["18:45", "Claude Code", "ledger.delete_transaction", "5 ms", "ok"], deny: ["18:45", "Claude Code", "ledger.delete_transaction", "", "refused"] };
let story = null;
ask.addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const a = b.dataset.answer;
  if (a) {
    const again = Object.assign(document.createElement("button"), { type: "button", className: "quiet", textContent: "Ask me again" });
    result.replaceChildren(Object.assign(document.createElement("b"), { textContent: REPLY[a][0] }), Object.assign(document.createElement("code"), { textContent: REPLY[a][1] }), again);
    ask.dataset.state = a; again.focus({ preventScroll: true });
  } else { ask.dataset.state = "asking"; $("[data-answer]", ask).focus({ preventScroll: true }); }
  story?.answer(a || "", a ? LOGGED[a] : null);
});

// ------------------------------------------------------------------ one call, end to end: the wire is drawn as you read
const line = $(".line"), nav = $(".nav"), theme = $("meta[name=theme-color]");
let lastY = scrollY, line0 = 0, line1 = 1;
const measure = () => { const r = line.getBoundingClientRect(); line0 = r.top + scrollY - innerHeight * 0.88; line1 = innerHeight * 0.5 + r.height * 0.4; };
function onScroll() {
  const y = scrollY, dark = story ? story.dark(y) : y < $(".story").offsetHeight - 40, end = $("footer").getBoundingClientRect().top < 60;
  if (Math.abs(y - lastY) > 6) { nav.classList.toggle("away", y > lastY && y > innerHeight * 0.3); lastY = y; }
  nav.classList.toggle("over", y > innerHeight * 0.3);
  const at = dark || end ? "dark" : "ivory";
  if (root.dataset.at !== at) { root.dataset.at = at; theme.content = at === "dark" ? "#4a0d18" : "#f6ecda"; }
  if (!still()) line.style.setProperty("--p", Math.min(1, Math.max(0, (y - line0) / line1)).toFixed(4));
  story?.scroll(y);
}
addEventListener("scroll", onScroll, { passive: true });
new ResizeObserver(() => { measure(); onScroll(); }).observe(document.body);

// ------------------------------------------------------------------ the last Sock
const nap = $(".nap"), said = $("[data-nap]"); let napping = 0;
nap.addEventListener("click", () => {
  nap.classList.add("up"); said.textContent = "It was only you.";
  clearTimeout(napping); napping = setTimeout(() => { nap.classList.remove("up"); said.textContent = "Nothing needs you."; }, 2600);
});

startTools();
const jump = (id, smooth = true) => {
  const where = story?.places[id];
  if (where !== undefined) scrollTo({ top: where, behavior: smooth ? "smooth" : "instant" });
  else (id === "top" ? document.body : document.getElementById(id))?.scrollIntoView({ behavior: smooth && !calm.matches ? "smooth" : "instant" });
};
document.addEventListener("click", (e) => {
  const a = e.target.closest('a[href^="#"]'); if (!a) return;
  e.preventDefault(); const id = a.getAttribute("href").slice(1);
  history.replaceState(null, "", id === "top" ? location.pathname : "#" + id); jump(id);
  if (a.classList.contains("skip")) $(".tool .head").focus({ preventScroll: true });
});
if (!still()) story = await startStory(TOKENS).catch((err) => { console.warn("3D is off:", err); root.classList.remove("live", "ready"); return null; });
measure(); onScroll();
if (location.hash.length > 1) jump(location.hash.slice(1), false);
