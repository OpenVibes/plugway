// Log: calls as they happen, and what they add up to.
import * as api from "../api.js";
import { debounce, h, select } from "../ui.js";
import { state } from "../store.js";
import { callList, STATUS } from "../calls.js";
import { usage } from "../usage.js";

export function mount(root, at) {
  const tab = at.args[0] === "usage" ? "usage" : "calls";
  const link = (id, label, href) => h("a", { href, ...(tab === id && { "aria-current": "page" }) }, label);
  root.dataset.title = tab === "usage" ? "Usage" : "Log";
  root.append(h("header", { class: "page-head" }, h("h1", {}, "Log"),
    h("nav", { class: "subtabs", "aria-label": "Log" }, link("calls", "Calls", "#/log"), link("usage", "Usage", "#/log/usage"))));
  if (tab === "usage") return usage(root);

  const start = { app: at.query.get("app") ?? "", key: at.query.get("key") ?? "", q: at.query.get("q") ?? "", status: "" };
  const list = callList({ ...start });
  const search = h("input", { type: "search", value: start.q, placeholder: "Search calls", "aria-label": "Search calls", oninput: debounce(() => list.filter({ q: search.value.trim() }), 250) });
  const keySlot = h("span", {});
  const keys = (all) => keySlot.replaceChildren(select([["", "Every key"], ...all.map((k) => [k.id, k.name])], start.key, (key) => list.filter({ key }), { "aria-label": "Key" }));
  keys([]);
  root.append(h("div", { class: "toolbar" }, search,
    select([["", "Every app"], ...state.apps.map((a) => [a.slug, a.name]), ["plugway", "Plugway itself"]], start.app, (app) => list.filter({ app }), { "aria-label": "App" }),
    keySlot,
    select([["", "Every outcome"], ...Object.entries(STATUS)], "", (status) => list.filter({ status }), { "aria-label": "Outcome" })), list.el);
  api.get("/keys").then((r) => keys(r.keys), () => {});
  return { destroy: list.destroy };
}
