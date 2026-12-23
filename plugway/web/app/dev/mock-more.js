// The rest of the stand-in: keys, profiles, sets, approvals, calls, usage, activity, import and settings.
import { at } from "./mock-data.js";
import { changed, db, given, log, makeApp, newId, profileOut, refuse, send, toolFor, wake, words } from "./mock.js";

const AGENTS = ["claude-code 2.1", "codex 0.52", "opencode 1.0"];
const SAMPLE = [
  ["library.search_notes", { query: "heat pumps", limit: 5 }, 184, 6120], ["recipes.plan_week", { people: 2, avoid: ["mushrooms"] }, 912, 2210],
  ["ledger.monthly_report", { month: "2026-11" }, 240, 3870], ["library.get_note", { id: 412 }, 38, 8904],
  ["photos.search_photos", { query: "red bicycle", limit: 10 }, 655, 1420], ["weather.get_forecast", { place: "Lisbon", days: 3 }, 2380, 960],
  ["recipes.shopping_list", { days: 7 }, 61, 740], ["trips.get_trip", { id: 7 }, 88, 5210],
];

const appRef = (slug) => { const a = db.apps.find((x) => x.slug === slug); return { slug, name: a?.name ?? slug, color: a?.color ?? "#B9A79C" }; };

// A list shows the arguments in one line; a single call shows them as they were sent.
const sent = new Map();

function makeCall([ref, args, ms, chars], minutes, extra = {}) {
  const [app, tool] = ref.split(".");
  const id = newId();
  sent.set(id, args);
  return { id, at: at(minutes), agent: AGENTS[Math.abs(Math.round(minutes)) % 3], key: { id: 1, name: "Claude Code, laptop" }, app, tool, ref, args: Object.entries(args).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join(", "), ms, chars, status: "ok", message: null, note: null, ...extra };
}

function firstCalls() {
  const list = Array.from({ length: 74 }, (_, i) => makeCall(SAMPLE[(i * 5) % SAMPLE.length], -2 - i * 11));
  list[2] = makeCall(["postbox.list_messages", { folder: "inbox" }, 4, 52], -19, { status: "error", message: "FAILED: Postbox is down since 10:42." });
  list[5] = makeCall(["workbench.run_script", { project: "site", script: "deploy" }, 45020, 88], -40, { status: "waiting", message: "NOT DONE: waiting for approval #41 (Workbench run_script)." });
  list[9] = makeCall(["postbox.send_draft", { id: "d-88" }, 2, 61], -96, { status: "refused", message: "NOT DONE: postbox.send_draft is blocked by the person." });
  list[12] = makeCall(["trips.get_trip", { id: 7 }, 4310, 5210], -132, { note: "woke Trips in 2.6 s" });
  return list.sort((a, b) => b.at.localeCompare(a.at));
}

function approval(kind, app, tool, args, reason, minutes, extra = {}) {
  return {
    id: newId(), kind, status: "pending", app, tool, args: JSON.stringify(args, null, 2), reason, agent: "claude-code 2.1", key: { id: 1, name: "Claude Code, laptop" }, profile: { id: 1, name: "Everything" },
    created_at: at(minutes), expires_at: at(minutes + 30), decided_at: null, decided_by: null, decision: null, used: false, ...extra,
  };
}

export function moreState(blank) {
  const app = (slug, name, color) => ({ slug, name, color });
  const workbench = app("workbench", "Workbench", "#B8B08D");
  const ledger = app("ledger", "Ledger", "#6EC6B8");
  const answered = (minutes, by, decision, used = true) => ({ status: decision ? "allowed" : "denied", decided_at: at(minutes), decided_by: by, decision, used });
  const profile = (id, name, more = {}) => ({ id, name, is_default: id === 1, mode: "compact", apps: "all", set_id: null, read_only: false, wake: {}, pins: [], ...more });
  const key = (id, name, profile_id, prefix, last, agent, calls, scope = "agent") => ({ id, name, scope, profile_id, prefix, created_at: at(-60 * 24 * (20 - id)), last_used_at: last, last_agent: agent, calls_24h: calls });
  return {
    undo: new Map(),
    keys: blank ? [] : [
      key(1, "Claude Code, laptop", 1, "pwk_7fQ2", at(-1), "claude-code 2.1", 71), key(2, "Codex, desktop", 1, "pwk_b90L", at(-340), "codex 0.52", 12),
      key(3, "Small local model", 2, "pwk_Zk4w", at(-60 * 26), "opencode 1.0", 0), key(4, "Wall dashboard", 1, "pwk_1mXc", null, null, 0, "read"),
    ],
    profiles: [profile(1, "Everything", blank ? {} : { pins: ["library.search_notes"] }), ...(blank ? [] : [profile(2, "Small model", { apps: ["recipes", "library", "weather", "trips"], read_only: true, wake: { trips: "ask" } })])],
    sets: blank ? [] : [
      { id: 1, name: "Household", apps: ["recipes", "ledger", "garden"], on: false, on_since: null, idle_minutes: 120, last_call_at: at(-60 * 28), ends_at: null },
      { id: 2, name: "Reading", apps: ["library", "photos"], on: true, on_since: at(-90), idle_minutes: 120, last_call_at: at(-4), ends_at: at(116) },
    ],
    approvals: blank ? [] : [
      approval("tool", workbench, "run_script", { project: "site", script: "deploy", args: ["--production"], token: "[hidden]" }, "The build is green and you asked me to put it live.", -2),
      approval("wake", workbench, null, {}, "I need the last build log to see why the test fails.", -6, { agent: "codex 0.52", key: { id: 2, name: "Codex, desktop" } }),
      approval("tool", ledger, "delete_entry", { entry: 3318 }, "It is booked twice.", -340, answered(-339, "phone", "once")),
      approval("tool", ledger, "reset_month", { month: "2026-10" }, "To import the month again.", -1500, answered(-1498, "web", null, false)),
      approval("tool", workbench, "run_script", { project: "site", script: "lint" }, "", -2900, { status: "expired" }),
    ],
    calls: blank ? [] : firstCalls(),
    activity: blank ? [] : [
      { id: 90, at: at(-18), who: "Plugway", via: "plugway", text: "Postbox stopped answering", app: "postbox", undoable: false, undone: false },
      { id: 89, at: at(-90), who: "Maya", via: "phone", text: "Photos switched on", app: "photos", undoable: false, undone: false },
      { id: 88, at: at(-1500), who: "claude-code 2.1", via: "mcp", text: "Recipes: note changed", app: "recipes", undoable: true, undone: false },
      { id: 87, at: at(-4300), who: "Maya", via: "web", text: "Garden: on demand → off", app: "garden", undoable: true, undone: true },
    ],
    machines: blank ? [] : [{
      id: 1, name: "laptop", os: "macOS", seen_at: at(-200),
      agents: [
        { agent: "claude-code", path: "~/.claude.json", state: "mixed", entries: [
          { name: "plugway", transport: "http", url: "http://my-server:8640/mcp", command: "", has_key: true, status: "plugway", app: null },
          { name: "recipes", transport: "http", url: "http://my-server:9001/mcp", command: "", has_key: true, status: "plugged", app: "recipes" },
          { name: "sketchpad", transport: "http", url: "http://my-server:9022/mcp", command: "", has_key: true, status: "new", app: null },
          { name: "calculator", transport: "stdio", url: "", command: "npx -y @example/calculator", has_key: false, status: "new", app: null }] },
        { agent: "codex", path: "~/.codex/config.toml", state: "separate", entries: [{ name: "editor", transport: "stdio", url: "", command: "/Applications/Editor.app/mcp", has_key: false, status: "unsupported", app: null, why: "the command only exists on that computer" }] }],
    }],
    settings: {
      answer_limit: 20000, ask_wait_s: 45, call_timeout_s: 120, wake_timeout_s: 60, log_days: 30, public_url: "http://my-server:8640", timezone: "UTC", version: "0.1.0",
      helper: { connected: true, error: null, units: 9 }, tray: { connected: false, error: "Its socket isn't there." },
      links: { pingmail: { url: "", has_key: false, on: false, error: null }, webyard: { url: "http://my-server:8800", has_key: true, on: true, error: null } },
    },
  };
}

const keyOut = (k) => ({ ...k, profile_name: db.profiles.find((p) => p.id === k.profile_id)?.name ?? "" });
const byId = (list, id, what) => list.find((x) => x.id === Number(id)) ?? refuse(404, `There is no such ${what}.`);
const pendingCount = () => db.approvals.filter((a) => a.status === "pending").length;
const profileFields = ["name", "mode", "apps", "set_id", "read_only", "wake", "pins"];
const pick = (from, keys) => Object.fromEntries(keys.filter((k) => k in from).map((k) => [k, from[k]]));

function page(list, query, id = (x) => x.id) {
  const before = Number(query.get("before")) || Infinity;
  const from = before === Infinity ? 0 : list.findIndex((x) => id(x) === before) + 1;
  const limit = Number(query.get("limit")) || 50;
  const part = list.slice(from, from + limit);
  return { part, next_before: from + limit < list.length ? id(part.at(-1)) : null };
}

function instructions() {
  const { text, updated_at } = db.instructions;
  return { text, words: words(text), tokens: Math.ceil(text.length / 4), limit_words: 400, updated_at };
}

function switchSet(set, on) {
  Object.assign(set, { on, on_since: on ? at(0) : null, ends_at: on ? at(set.idle_minutes) : null });
  for (const app of db.apps.filter((a) => set.apps.includes(a.slug) && a.power.can && a.mode !== "disconnected")) {
    if (on && ["asleep", "off"].includes(app.state)) wake(app, false);
    if (!on && app.state === "on" && app.mode !== "always" && !app.held) { Object.assign(app, { state: app.mode === "off" ? "off" : "asleep", sleeps_at: null, state_since: at(0) }); changed(app); }
  }
  log(`Set ${set.name} switched ${on ? "on" : "off"}`);
  send("sets");
}

export const moreRoutes = {
  "GET /keys": () => ({ keys: db.keys.map(keyOut) }),
  "POST /keys": ({ body: b }) => {
    const secret = Array.from(crypto.getRandomValues(new Uint8Array(24)), (n) => "abcdefghijkmnpqrstuvwxyz23456789"[n % 32]).join("");
    const key = { id: newId(), name: b.name, scope: b.scope, profile_id: b.profile_id ?? 1, prefix: `pwk_${secret.slice(0, 4)}`, created_at: at(0), last_used_at: null, last_agent: null, calls_24h: 0 };
    db.keys.push(key);
    log(`Key ${b.name} made`);
    return { key: keyOut(key), token: `pwk_${secret}` };
  },
  "PATCH /keys/:id": ({ id, body: b }) => { const k = byId(db.keys, id, "key"); Object.assign(k, pick(b, ["name", "profile_id"])); return { key: keyOut(k) }; },
  "DELETE /keys/:id": ({ id }) => { const k = byId(db.keys, id, "key"); db.keys = db.keys.filter((x) => x !== k); log(`Key ${k.name} revoked`); return { ok: true }; },

  "GET /tools": ({ query }) => {
    const profile = byId(db.profiles, query.get("profile") ?? 1, "profile");
    const has = (k, v) => !query.get(k) || query.get(k) === v;
    const q = (query.get("q") ?? "").toLowerCase();
    const tools = db.tools.map((t) => toolFor(t, profile)).filter((t) => has("app", t.app) && has("kind", t.kind) && has("policy", t.policy) && `${t.ref} ${t.description}`.toLowerCase().includes(q));
    return { tools, total: tools.length };
  },
  "PUT /profiles/:id/policies": ({ id, body: b }) => {
    const profile = byId(db.profiles, id, "profile");
    let count = 0;
    for (const { ref, policy } of b.policies) {
      const key = `${id}/${ref}`;
      if ((db.rules.get(key) ?? null) === policy) continue;
      if (policy === null) db.rules.delete(key);
      else db.rules.set(key, policy);
      count++;
    }
    if (count) { log(`${profile.name}: ${count === 1 ? `${b.policies[0].ref} set to ${b.policies[0].policy ?? "default"}` : `${count} rules changed`}`); send("profiles"); }
    return { profile: profileOut(profile), changed: count };
  },

  "GET /profiles": () => ({ profiles: db.profiles.map(profileOut) }),
  "POST /profiles": ({ body: b }) => {
    const p = { id: newId(), is_default: false, mode: "compact", apps: "all", set_id: null, read_only: false, wake: {}, pins: [], ...pick(b, profileFields) };
    db.profiles.push(p);
    log(`Profile ${p.name} made`);
    send("profiles");
    return { profile: profileOut(p) };
  },
  "PATCH /profiles/:id": ({ id, body: b }) => { const p = byId(db.profiles, id, "profile"); Object.assign(p, pick(b, profileFields)); send("profiles"); return { profile: profileOut(p) }; },
  "DELETE /profiles/:id": ({ id }) => {
    const p = byId(db.profiles, id, "profile");
    if (p.is_default) refuse(409, "The default profile can't be deleted.");
    if (db.keys.some((k) => k.profile_id === p.id)) refuse(409, `Keys still use ${p.name}. Give them another profile first.`);
    db.profiles = db.profiles.filter((x) => x !== p);
    send("profiles");
    return { ok: true };
  },
  "GET /profiles/:id/preview": ({ id }) => given(byId(db.profiles, id, "profile")),

  "GET /instructions": instructions,
  "PUT /instructions": ({ body: b }) => {
    if (words(b.text) > 300) refuse(400, "That is more than 300 words. Shorten it so that the list of apps still fits.");
    const before = db.instructions.text;
    db.instructions = { text: b.text, updated_at: at(0) };
    log("Instructions changed", null, () => { db.instructions = { text: before, updated_at: at(0) }; });
    return instructions();
  },

  "GET /sets": () => ({ sets: db.sets }),
  "POST /sets": ({ body: b }) => {
    const set = { id: newId(), name: b.name, apps: b.apps, on: false, on_since: null, idle_minutes: b.idle_minutes ?? 120, last_call_at: null, ends_at: null };
    db.sets.push(set);
    log(`Set ${b.name} made`);
    send("sets");
    return { set };
  },
  "PATCH /sets/:id": ({ id, body: b }) => { const set = byId(db.sets, id, "set"); Object.assign(set, pick(b, ["name", "apps", "idle_minutes"])); send("sets"); return { set }; },
  "DELETE /sets/:id": ({ id }) => { db.sets = db.sets.filter((s) => s.id !== Number(id)); send("sets"); return { ok: true }; },
  "POST /sets/:id/switch": ({ id, body: b }) => { const set = byId(db.sets, id, "set"); switchSet(set, b.on); return { set }; },

  "GET /approvals": ({ query }) => {
    const list = db.approvals.filter((a) => query.get("status") !== "pending" || a.status === "pending");
    return { approvals: page(list, query).part, pending: pendingCount() };
  },
  "POST /approvals/:id": ({ id, body: b }) => {
    const a = byId(db.approvals, id, "approval");
    if (a.status !== "pending") refuse(409, "This was already answered.");
    const yes = b.decision !== "deny";
    Object.assign(a, { status: yes ? "allowed" : "denied", decision: yes ? b.decision : null, decided_at: at(0), decided_by: "web" });
    if (yes && b.decision === "always" && a.kind === "tool") db.rules.set(`${a.profile.id}/${a.app.slug}.${a.tool}`, "allow");
    if (yes && a.kind === "wake") wake(db.apps.find((x) => x.slug === a.app.slug), false);
    send("approval", { approval: a, pending: pendingCount() });
    return { approval: a };
  },

  "GET /calls": ({ query }) => {
    const has = (k, v) => !query.get(k) || query.get(k) === String(v);
    const q = (query.get("q") ?? "").toLowerCase();
    const list = db.calls.filter((c) => has("app", c.app) && has("tool", c.tool) && has("status", c.status) && has("key", c.key?.id) && `${c.ref} ${c.args} ${c.agent}`.toLowerCase().includes(q));
    const { part, next_before } = page(list, query);
    return { calls: part, next_before };
  },
  "GET /calls/:id": ({ id }) => { const call = byId(db.calls, id, "call"); return { call: { ...call, args: sent.get(id) } }; },
  "GET /usage": ({ query }) => {
    const n = Number(query.get("days") ?? 30);
    const days = Array.from({ length: n }, (_, i) => ({ date: at((i - n + 1) * 1440).slice(0, 10), calls: db.calls.length ? 40 + ((i * 53) % 71) + (i % 7 > 4 ? -30 : 0) : 0, errors: db.calls.length && i % 6 === 1 ? 4 : 0 }));
    const used = db.tools.filter((t) => t.calls_30d).sort((a, b) => b.calls_30d - a.calls_30d);
    return {
      days, tools: used.map((t) => ({ ref: t.ref, calls: t.calls_30d, errors: t.errors_30d, avg_ms: 60 + t.tokens })), never: db.tools.filter((t) => !t.calls_30d).map((t) => ({ ref: t.ref, tokens: t.tokens })),
      failing: db.calls.length ? [{ ref: "postbox.list_messages", errors: 9, last_error: "Postbox answered 502." }, { ref: "photos.search_photos", errors: 2, last_error: "It took longer than 120 s." }] : [],
      apps: db.apps.map((a) => ({ slug: a.slug, calls: a.calls_24h * n, errors: a.errors_24h, avg_ms: 180 })).filter((a) => a.calls).sort((a, b) => b.calls - a.calls),
      agents: db.calls.length ? [{ name: "claude-code", calls: 1204 }, { name: "codex", calls: 388 }, { name: "opencode", calls: 61 }] : [], saved_tokens: db.calls.length ? 41200 * n : 0, sessions: db.calls.length ? 7 * n : 0,
    };
  },
  "GET /activity": ({ query }) => { const { part, next_before } = page(db.activity, query); return { items: part, next_before }; },
  "POST /activity/:id/undo": ({ id }) => {
    const item = byId(db.activity, id, "change");
    if (item.undone || !item.undoable) refuse(409, "It changed again since, so this can't be undone.");
    db.undo.get(item.id)?.();
    item.undone = true;
    send("apps");
    return { item };
  },

  "GET /import": () => ({ machines: db.machines }),
  "POST /import/:id/add": ({ id, body: b }) => {
    const machine = byId(db.machines, id, "computer");
    const added = [];
    const skipped = [];
    for (const { agent, name } of b.entries) {
      const entry = machine.agents.find((a) => a.agent === agent)?.entries.find((e) => e.name === name);
      if (!entry || entry.status !== "new") { skipped.push({ name, why: "It is already plugged in." }); continue; }
      const [command, ...args] = entry.command.split(" ");
      const app = makeApp({ name: name.replace(/^./, (c) => c.toUpperCase()), transport: entry.transport, url: entry.url, command, args, key: entry.has_key ? "made-up-key" : "" });
      Object.assign(entry, { status: "plugged", app: app.slug });
      added.push(app);
    }
    return { added, skipped };
  },
  "DELETE /import/:id": ({ id }) => { db.machines = db.machines.filter((m) => m.id !== Number(id)); return { ok: true }; },
  "GET /settings": () => db.settings,
  "PATCH /settings": ({ body: b }) => {
    Object.assign(db.settings, pick(b, ["answer_limit", "ask_wait_s", "call_timeout_s", "wake_timeout_s", "log_days"]));
    for (const [name, { key, ...rest }] of Object.entries(b.links ?? {})) Object.assign(db.settings.links[name], rest, key !== undefined && { has_key: key !== "" });
    send("settings");
    return db.settings;
  },
  "POST /settings/links/:name/test": ({ name }) => (db.settings.links[name]?.has_key ? { ok: true, detail: "It answered. The key works." } : { ok: false, detail: "Add its address and key first." }),
};

// One made-up agent calls something.
export function tick() {
  const call = makeCall(SAMPLE[Math.floor(Math.random() * SAMPLE.length)], 0);
  const app = db.apps.find((a) => a.slug === call.app);
  if (!app || app.state !== "on") return;
  db.calls.unshift(call);
  app.calls_24h++;
  app.last_call_at = call.at;
  if (app.sleeps_at) app.sleeps_at = at(app.idle_minutes);
  send("call", { call });
  changed(app);
}
