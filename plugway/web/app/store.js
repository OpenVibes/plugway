// What several pages share, kept fresh by the event stream.
import * as api from "./api.js";

export const state = {
  me: null, version: "",
  apps: [], totals: null, profiles: [], sets: [], pending: 0,
  profileId: null, // the profile whose rules are shown on Tools and on an app's page
  live: "waking", // on | waking | down, worn by Sock in the top bar
  retryAt: null,
};

const listeners = new Map();
export function on(type, fn) {
  if (!listeners.has(type)) listeners.set(type, new Set());
  listeners.get(type).add(fn);
  return () => listeners.get(type).delete(fn);
}
export function emit(type, detail) {
  for (const fn of [...(listeners.get(type) ?? [])]) fn(detail);
}

// Subscribes a page to several events; returns one function that ends them all.
export function follow(map) {
  const offs = Object.entries(map).map(([type, fn]) => on(type, fn));
  return () => offs.forEach((off) => off());
}

export const appBySlug = (slug) => state.apps.find((a) => a.slug === slug);
export const currentProfile = () =>
  state.profiles.find((p) => p.id === state.profileId) ?? state.profiles.find((p) => p.is_default) ?? state.profiles[0];

export async function loadApps() {
  const { apps, totals } = await api.get("/apps");
  Object.assign(state, { apps, totals });
  emit("apps");
}
export async function loadProfiles() {
  state.profiles = (await api.get("/profiles")).profiles;
  emit("profiles");
}
export async function loadSets() {
  state.sets = (await api.get("/sets")).sets;
  emit("sets");
}
export async function loadPending() {
  setPending((await api.get("/approvals?status=pending&limit=1")).pending);
}
export function setPending(n) {
  state.pending = n;
  emit("pending");
}

export function putApp(app) {
  const i = state.apps.findIndex((a) => a.id === app.id);
  if (i < 0) return void loadApps().catch(() => {});
  state.apps[i] = app;
  emit("app", app);
  return undefined;
}

export const loadAll = () => Promise.all([loadApps(), loadProfiles(), loadSets(), loadPending()]);

// ---- live events ----

let stream = null;
let retry = 0;
let wait = 1000;
let running = false;
let opened = false;
const waiting = {};

function later(name, load) {
  clearTimeout(waiting[name]);
  waiting[name] = setTimeout(() => load().catch(() => {}), 150);
}

function onEvent(type, data) {
  if (type === "app") putApp(data.app);
  else if (type === "apps") later("apps", loadApps);
  else if (type === "sets") later("sets", loadSets);
  else if (type === "profiles") later("profiles", loadProfiles);
  else if (type === "approval") {
    setPending(data.pending);
    emit("approval", data.approval);
  } else emit(type, type === "call" ? data.call : data);
}

function setLive(live) {
  state.live = live;
  emit("live");
}

async function connect() {
  if (!running) return;
  stream?.close();
  stream = await api.openEvents({
    onEvent,
    onOpen() {
      wait = 1000;
      state.retryAt = null;
      setLive("on");
      // Anything may have changed while the line was down.
      if (opened) loadAll().then(() => emit("resync"), () => {});
      opened = true;
    },
    onError: lost,
  });
}

async function lost() {
  stream?.close();
  stream = null;
  if (!running) return;
  clearTimeout(retry);
  retry = setTimeout(connect, wait);
  state.retryAt = Date.now() + wait;
  wait = Math.min(wait * 2, 30000);
  setLive(state.live === "on" ? "waking" : state.live);
  try {
    await api.get("/auth/me");
  } catch (error) {
    if (error.status === 401) window.dispatchEvent(new Event("signed-out"));
    else if (running && !stream) setLive("down");
  }
}

export function retryNow() {
  wait = 1000;
  clearTimeout(retry);
  connect();
}

export function startEvents() {
  if (running) return;
  running = true;
  opened = false;
  connect();
}

export function stopEvents() {
  running = false;
  clearTimeout(retry);
  stream?.close();
  stream = null;
}

window.addEventListener("online", () => { if (running && state.live !== "on") retryNow(); });
