// The three steps of a new Plugway. Each ticks itself; the list is gone once all are done.
import * as api from "./api.js";
import { h, icon } from "./ui.js";
import { on, state } from "./store.js";

// The command line signs in with a key as well, but it isn't an agent.
const usedByAgent = (key) => key.last_agent && !key.last_agent.startsWith("plugway-cli");

export function firstSteps() {
  let keys = null;
  const el = h("ol", { class: "steps", hidden: true });

  async function load() {
    if (keys?.some(usedByAgent)) return;
    try { keys = (await api.get("/keys")).keys; } catch { return; }
    draw();
  }

  function draw() {
    if (!keys) return;
    const steps = [
      [state.apps.length > 0, "Plug in an app", "Paste its address and its key.", "#/?plug=1"],
      [keys.length > 0, "Make a key", "One for each agent, so you can tell them apart.", "#/agents?new=1"],
      [keys.some(usedByAgent), "Connect an agent", "Paste the setup text that comes with the key. This ticks itself at its first call.", "#/agents"],
    ];
    el.hidden = steps.every(([done]) => done);
    el.replaceChildren(...steps.map(([done, title, text, to], i) => h("li", { class: done ? "done" : "" },
      h("span", { class: "step-no", "aria-hidden": "true" }, done ? icon("check", 16) : i + 1),
      h("span", {}, done ? h("strong", {}, title, h("span", { class: "sr-only" }, ", done")) : h("a", { href: to }, title), h("small", {}, text)))));
  }

  const off = on("call", load);
  load();
  return { el, draw, destroy: off };
}
