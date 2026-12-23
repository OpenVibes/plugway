// An app has two separate things to change. Its switch says whether agents may use it, and never touches its server.
// Its modes, and the button to wake it or let it sleep, start and stop the server.
import * as api from "./api.js";
import { ask } from "./ui.js";
import { appBySlug, putApp } from "./store.js";
import { isGiven } from "./format.js";
import { rocker } from "./rocker.js";

const view = (app) => ({ on: isGiven(app), waiting: app.state === "waking" });

export function appRocker(app, { big = false } = {}) {
  const el = rocker({
    label: `${app.name}, agents can use it`, big, ...view(app),
    async toggle(on) {
      el.update(await give(appBySlug(app.slug) ?? app, on));
    },
  });
  el.update = (next) => {
    el.set(view(next));
    el.classList.toggle("dead", next.state === "down"); // tipped to on, but nothing is lit
    el.title = isGiven(next) ? "Agents can use it" : "Agents can't use it";
  };
  el.update(app);
  return el;
}

async function give(app, on) {
  let next = on && app.state === "off" ? app : (await api.post(`/apps/${app.slug}/${on ? "connect" : "disconnect"}`)).app;
  // Its server was stopped by its mode, so showing it to agents isn't enough.
  if (on && next.state === "off") next = (await api.post(`/apps/${app.slug}/power`, { on })).app;
  putApp(next);
  return next;
}

// Asks first when stopping the server would stop something else. Answers false when the person changed their mind.
async function stopping(app, yes, stop) {
  if (app.outside_use) {
    const answer = await ask({
      title: `${app.name} is also used outside your agents`,
      text: [
        app.outside_note || "Something other than an agent uses it, and would stop working.",
        "Hiding it from agents leaves it running.",
      ],
      choices: [["yes", yes, "danger"], ["hide", "Hide it from agents instead", "primary"]],
    });
    if (answer === "hide") {
      await give(app, false);
      return true;
    }
    if (answer !== "yes") return false;
  }
  putApp((await stop(app.outside_use ? { confirm: true } : {})).app);
  return true;
}

export async function setMode(app, mode) {
  const change = (more) => api.patch(`/apps/${app.slug}`, { mode, ...more });
  if (mode !== "always") return stopping(app, mode === "off" ? "Stop it" : "Let it sleep", change);
  putApp((await change()).app);
  return true;
}

export async function wakeNow(app) {
  putApp((await api.post(`/apps/${app.slug}/power`, { on: true })).app);
}

export const sleepNow = (app) => stopping(app, "Let it sleep", (more) => api.post(`/apps/${app.slug}/power`, { on: false, ...more }));
