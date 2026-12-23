// REST and live events. `?mock=1` on this computer swaps in dev/mock.js; nothing else can.

export class ApiError extends Error {
  constructor(status, body) {
    super(sentence(status, body?.detail));
    this.status = status;
  }
}

function sentence(status, detail) {
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) return detail.map((d) => d.msg || String(d)).join(". ");
  if (status === 0) return "Can't reach Plugway. Check your connection and try again.";
  return `Plugway answered with an error (${status}). Try again.`;
}

const local = ["localhost", "127.0.0.1"].includes(location.hostname);
export const isMock = local && new URLSearchParams(location.search).get("mock") === "1";

let mockModule = null;
const mock = () => (mockModule ??= import("./dev/mock.js"));

async function send(method, path, body) {
  if (isMock) {
    const { status, data } = await (await mock()).request(method, path, body);
    return settle(status, data, path);
  }
  const options = { method, headers: {}, credentials: "same-origin" };
  if (method !== "GET") options.headers["X-Plugway"] = "1";
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(`/api/v1${path}`, options);
  } catch {
    throw new ApiError(0, null);
  }
  const data = await response.json().catch(() => null);
  return settle(response.status, data, path);
}

function settle(status, data, path) {
  if (status >= 200 && status < 300) return data;
  if (status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("signed-out"));
  throw new ApiError(status, data);
}

export const get = (path) => send("GET", path);
export const post = (path, body = {}) => send("POST", path, body);
export const put = (path, body = {}) => send("PUT", path, body);
export const patch = (path, body = {}) => send("PATCH", path, body);
export const del = (path) => send("DELETE", path);

export function query(params) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== "" && v !== null && v !== undefined) q.set(k, v);
  const text = q.toString();
  return text ? `?${text}` : "";
}

const EVENTS = ["app", "apps", "approval", "call", "sets", "profiles", "settings"];

export async function openEvents({ onOpen, onError, onEvent }) {
  if (isMock) return (await mock()).openEvents({ onOpen, onError, onEvent });
  const source = new EventSource("/api/v1/events");
  source.onopen = onOpen;
  source.onerror = onError;
  for (const name of EVENTS) {
    source.addEventListener(name, (event) => {
      let data;
      try { data = JSON.parse(event.data); } catch { return; }
      onEvent(name, data);
    });
  }
  return { close: () => source.close() };
}
