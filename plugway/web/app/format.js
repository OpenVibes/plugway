// Numbers, times and the words for an app's state.

export const num = (n) => Number(n ?? 0).toLocaleString("en-US");
export const plural = (n, one, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;

// Seconds only matter for today; an older time carries its day instead.
export function clock(iso, seconds = false) {
  const d = new Date(iso);
  const today = d.toDateString() === new Date().toDateString();
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", ...(seconds && today && { second: "2-digit" }) });
  return today ? time : `${day(iso)}, ${time}`;
}

export const day = (iso) => new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" });

export function ago(iso) {
  if (!iso) return "never";
  const s = Math.max(0, (Date.now() - new Date(iso)) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 86400 * 30) return plural(Math.round(s / 86400), "day") + " ago";
  return day(iso);
}

export function until(iso) {
  const s = Math.max(0, (new Date(iso) - Date.now()) / 1000);
  if (s < 60) return "under a minute";
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${Math.round(s / 3600)} h`;
}

export const ms = (n) => (n < 1000 ? `${Math.round(n)} ms` : `${(n / 1000).toFixed(1)} s`);
export const size = (chars) => (chars < 1000 ? num(chars) : `${(chars / 1000).toFixed(chars < 10000 ? 1 : 0)}k`);
export const words = (text) => (text.trim() ? text.trim().split(/\s+/).length : 0);
export const tokensOf = (text) => Math.ceil(text.length / 4);

export function minutes(n) {
  if (n < 60) return `${n} min`;
  return n % 60 ? `${Math.floor(n / 60)} h ${n % 60} min` : `${n / 60} h`;
}

// Whether agents may use it at all: asleep counts, because a call wakes it.
export const isGiven = (app) => !["off", "disconnected"].includes(app.state);

export const STATE_NAMES = {
  on: "On", waking: "Waking up", asleep: "Asleep", off: "Off", down: "Down", disconnected: "Hidden from agents",
};

export function stateWords(app) {
  if (app.state === "on" && app.held) return "On · stays on";
  if (app.state === "on" && app.sleeps_at) return `On · sleeps in ${until(app.sleeps_at)}`;
  if (app.state === "down" && app.state_since) return `Down since ${clock(app.state_since)}`;
  return STATE_NAMES[app.state] ?? app.state;
}

export function stateSentence(app) {
  const since = app.state_since ? ` since ${clock(app.state_since)}` : "";
  switch (app.state) {
    case "on":
      if (app.error) return `On${since}. ${app.error}`;
      if (app.held) return `On${since}. You woke it, so it stays on until you let it sleep.`;
      if (app.sleeps_at) return `On${since}. Falls asleep in ${until(app.sleeps_at)} if no agent calls it.`;
      return `On${since}.`;
    case "waking":
      return app.wake_ms ? `Waking up. This usually takes ${ms(app.wake_ms)}.` : "Waking up.";
    case "asleep":
      return app.wake_rule === "ask"
        ? `Asleep${since}. An agent that needs it asks you first.`
        : `Asleep${since}. It wakes when an agent calls it.`;
    case "off": return `Off${since}. Its server is stopped, and no agent can wake it.`;
    case "down": return `Down${since}. ${app.error || "It should be on, but it doesn't answer."}`;
    default: return `Hidden from agents${since}.${app.transport === "stdio" ? "" : " Its server is left as it is."}`;
  }
}
