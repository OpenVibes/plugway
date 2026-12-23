// Switching apps: the rocker and the modes share the warning for apps that are used outside agents.
import * as api from "./api.js";
import { ask } from "./ui.js";
import { appBySlug, putApp } from "./store.js";
import { isOn } from "./format.js";
import { rocker } from "./rocker.js";

const view = (app) => ({ on: isOn(app), waiting: app.state === "waking", disabled: app.state === "disconnected" });

export function appRocker(app, { big = false } = {}) {
  const el = rocker({
    label: `${app.name}, power`, big, ...view(app),
    async toggle(on) {
      const now = appBySlug(app.slug) ?? app;
      let confirm;
      if (!on && now.outside_use) {
        const answer = await warnOutside(now, "Switch it off");
        if (answer === "disconnect") await disconnect(now);
        if (answer !== "yes") return "cancelled";
        confirm = true;
      }
      const result = await api.post(`/apps/${app.slug}/power`, { on, ...(confirm && { confirm }) });
      putApp(result.app);
      el.update(result.app);
      return undefined;
    },
  });
  el.update = (next) => {
    el.set(view(next));
    el.classList.toggle("dead", next.state === "down"); // tipped to on, but nothing is lit
    el.title = next.state === "disconnected" ? "Connect it first" : "";
  };
  el.update(app);
  return el;
}

export const warnOutside = (app, yes) => ask({
  title: `${app.name} is also used outside your agents`,
  text: [
    app.outside_note || "Something other than an agent uses it, and would stop working.",
    "Disconnect only hides it from agents and leaves it running.",
  ],
  choices: [["yes", yes, "danger"], ["disconnect", "Disconnect instead", "primary"]],
});

export async function disconnect(app) {
  putApp((await api.post(`/apps/${app.slug}/disconnect`)).app);
}

// Returns false when the person changed their mind.
export async function setMode(app, mode) {
  let confirm;
  if (app.outside_use && (mode === "off" || mode === "on_demand")) {
    const answer = await warnOutside(app, mode === "off" ? "Switch it off" : "Let it sleep");
    if (answer === "disconnect") {
      await disconnect(app);
      return true;
    }
    if (answer !== "yes") return false;
    confirm = true;
  }
  putApp((await api.patch(`/apps/${app.slug}`, { mode, ...(confirm && { confirm }) })).app);
  return true;
}
