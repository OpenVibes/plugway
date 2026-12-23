// Rows of calls, used by the Log and by an app's page. A row opens in place.
import * as api from "./api.js";
import { add, button, failed, h, loading } from "./ui.js";
import { on } from "./store.js";
import { clock, ms, size } from "./format.js";

export const STATUS = { ok: "Ok", error: "Error", refused: "Refused", waiting: "Waiting" };

function row(call, short) {
  const more = h("div", { class: "call-more", hidden: true });
  const head = h("button", {
    type: "button", class: "call-head", "aria-expanded": "false",
    onclick: () => {
      more.hidden = !more.hidden;
      head.setAttribute("aria-expanded", String(!more.hidden));
      if (!more.hidden && !more.childElementCount) details(call, more);
    },
  },
  h("time", { datetime: call.at }, clock(call.at, true)),
  h("span", { class: `mark ${call.status}` }, STATUS[call.status] ?? call.status),
  h("span", { class: "call-ref" }, call.ref),
  h("span", { class: "call-args" }, call.args),
  !short && h("span", { class: "call-agent" }, call.agent),
  h("span", { class: "call-num" }, ms(call.ms)),
  !short && h("span", { class: "call-num" }, size(call.chars)));
  return h("li", { "data-id": call.id, "data-status": call.status }, head, more);
}

async function details(call, root) {
  root.replaceChildren(loading());
  let full;
  try {
    ({ call: full } = await api.get(`/calls/${call.id}`));
  } catch (error) {
    return root.replaceChildren(failed(error, () => details(call, root)));
  }
  root.replaceChildren();
  return add(root, [
    full.message && h("p", { class: `mark ${full.status}` }, full.message),
    full.note && h("p", {}, full.note),
    h("pre", { tabindex: "0" }, JSON.stringify(full.args, null, 2)),
    h("p", { class: "dim" }, `${full.agent}${full.key ? `, key “${full.key.name}”` : ""} · ${ms(full.ms)} · ${size(full.chars)} characters came back. Answers are never stored.`),
    h("p", {}, full.app && h("a", { href: `#/app/${full.app}` }, "Open the app"), " ", h("a", { href: `#/tools?q=${encodeURIComponent(full.ref)}` }, "Its rule")),
  ]);
}

// filters: {app, key, status, q}. New calls that match are put on top as they happen.
export function callList({ short = false, limit = 50, ...filters }) {
  const list = h("ul", { class: `calls ${short ? "short" : ""}` });
  const more = button("Show older calls", () => load(), "", { hidden: true });
  const el = h("div", {}, loading());
  let before = "";
  let turn = 0;

  async function load(fresh = false) {
    const mine = fresh ? ++turn : turn;
    if (fresh) before = "";
    more.disabled = true;
    try {
      const { calls, next_before } = await api.get(`/calls${api.query({ ...filters, before, limit })}`);
      if (mine !== turn) return;
      if (fresh) list.replaceChildren();
      list.append(...calls.map((c) => row(c, short)));
      before = next_before ?? "";
      more.hidden = short || !next_before;
      if (list.childElementCount) el.replaceChildren(list, more);
      else el.replaceChildren(h("p", { class: "dim" }, Object.values(filters).some(Boolean) && !short ? "No calls here. Try fewer filters." : "No calls yet."));
    } catch (error) {
      if (mine === turn) el.replaceChildren(failed(error, () => load(true)));
    }
    more.disabled = false;
  }

  function matches(call) {
    return (!filters.app || call.app === filters.app) && (!filters.status || call.status === filters.status)
      && (!filters.key || String(call.key?.id) === String(filters.key))
      && (!filters.q || `${call.ref} ${call.args} ${call.agent}`.toLowerCase().includes(filters.q.toLowerCase()));
  }

  const off = on("call", (call) => {
    if (!matches(call)) return;
    const old = list.querySelector(`[data-id="${call.id}"]`);
    if (old) return void old.replaceWith(row(call, short));
    if (!list.isConnected) el.replaceChildren(list, more);
    const added = row(call, short);
    added.classList.add("fresh");
    list.prepend(added);
    if (short && list.childElementCount > limit) list.lastElementChild.remove();
  });
  const offResync = on("resync", () => load(true));
  load(true);
  return {
    el, destroy() { off(); offResync(); },
    filter(next) { Object.assign(filters, next); load(true); },
  };
}
