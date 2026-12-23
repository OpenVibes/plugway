// Every tool in one table: search it, filter it, and set the rules for one tool or for many.
import * as api from "../api.js";
import { button, debounce, failed, h, icon, loading, select, toast } from "../ui.js";
import { appBySlug, currentProfile, follow, loadProfiles, state } from "../store.js";
import { num, plural } from "../format.js";
import { callsText, KINDS, POLICIES, policyControl, profilePicker, putPolicies } from "../policy.js";
import { sock } from "../sock.js";

export function mount(root, at) {
  const filters = { q: at.query.get("q") ?? "", app: at.query.get("app") ?? "", kind: "", policy: "", never: false };
  const picked = new Set();
  let tools = [];
  let last = null;

  const pickerSlot = h("span", {});
  const search = h("input", {
    type: "search", value: filters.q, placeholder: "Search tools", "aria-label": "Search tools",
    oninput: debounce(() => { filters.q = search.value; draw(); }, 80),
  });
  const appSlot = h("span", {});
  const count = h("p", { class: "dim", role: "status" });
  const bulk = h("div", { class: "bulk", hidden: true });
  const body = h("div", {}, loading());
  const filter = (key, options, label) => select(options, filters[key], (v) => { filters[key] = v; draw(); }, { "aria-label": label });

  root.append(
    h("header", { class: "page-head" }, h("h1", {}, "Tools"),
      h("label", { class: "inline" }, "Rules for the profile", pickerSlot)),
    h("div", { class: "toolbar" }, search, appSlot,
      filter("kind", [["", "Every kind"], ...Object.entries(KINDS)], "Kind"),
      filter("policy", [["", "Every rule"], ...POLICIES, ["changed", "Changed by me"]], "Rule"),
      h("label", { class: "tick" }, h("input", { type: "checkbox", onchange: (e) => { filters.never = e.target.checked; draw(); } }), h("span", {}, "Never used in 30 days"))),
    count, body, bulk);

  function drawPickers() {
    pickerSlot.replaceChildren(profilePicker(load));
    appSlot.replaceChildren(filter("app", [["", "Every app"], ...state.apps.map((a) => [a.slug, a.name])], "App"));
  }

  async function load() {
    try {
      ({ tools } = await api.get(`/tools${api.query({ profile: currentProfile()?.id })}`));
      draw();
    } catch (error) {
      body.replaceChildren(failed(error, load));
    }
  }

  function visible() {
    const asked = filters.q.toLowerCase().split(/\s+/).filter(Boolean);
    return tools.filter((t) => (!filters.app || t.app === filters.app) && (!filters.kind || t.kind === filters.kind)
      && (!filters.policy || (filters.policy === "changed" ? t.policy_from === "profile" : t.policy === filters.policy))
      && (!filters.never || !t.calls_30d)
      && asked.every((w) => `${t.ref} ${t.title} ${t.description}`.toLowerCase().includes(w)));
  }

  async function apply(refs, policy) {
    try {
      const { changed } = await putPolicies(refs, policy);
      await load();
      if (refs.length > 1) toast(`${plural(changed, "rule")} changed.`);
      return true;
    } catch (error) {
      toast(error.message, "bad");
      return false;
    }
  }

  async function pin(tool, target) {
    const profile = currentProfile();
    const pins = tool.pinned ? profile.pins.filter((p) => p !== tool.ref) : [...profile.pins, tool.ref];
    target.disabled = true;
    try {
      await api.patch(`/profiles/${profile.id}`, { pins });
      await loadProfiles();
      toast(tool.pinned ? `${tool.ref} is found by searching again.` : `${tool.ref} is now listed to ${profile.name} from the start.`);
      await load();
    } catch (error) {
      toast(error.message, "bad");
      target.disabled = false;
    }
  }

  function pickRow(tool, shown) {
    return (e) => {
      const on = e.target.checked;
      const range = e.shiftKey && last ? [last, tool.ref].map((r) => shown.findIndex((t) => t.ref === r)) : null;
      const refs = range && !range.includes(-1) ? shown.slice(Math.min(...range), Math.max(...range) + 1).map((t) => t.ref) : [tool.ref];
      refs.forEach((r) => (on ? picked.add(r) : picked.delete(r)));
      last = tool.ref;
      body.querySelectorAll("tr[data-ref]").forEach((r) => {
        r.classList.toggle("picked", picked.has(r.dataset.ref));
        r.querySelector(".pick-box").checked = picked.has(r.dataset.ref);
      });
      drawBulk(shown);
    };
  }

  function row(tool, shown) {
    const app = appBySlug(tool.app);
    const pinBtn = h("button", {
      type: "button", class: "plain pin", "aria-pressed": String(tool.pinned), title: tool.pinned ? "Unpin" : "Pin: list it to the agent from the start",
      "aria-label": `Pin ${tool.ref}`, onclick: (e) => pin(tool, e.currentTarget),
    }, icon("pin", 16));
    return h("tr", { "data-ref": tool.ref, class: picked.has(tool.ref) ? "picked" : "" },
      h("td", { class: "c-pick" }, h("input", { type: "checkbox", class: "pick-box", checked: picked.has(tool.ref), "aria-label": `Select ${tool.ref}`, onclick: pickRow(tool, shown) })),
      h("td", { class: "c-app" }, h("a", { href: `#/app/${tool.app}` }, app && sock(app.state, { size: 26, color: app.color }), h("span", {}, app?.name ?? tool.app))),
      h("th", { scope: "row", class: "c-tool" }, h("code", {}, tool.name), h("p", {}, tool.description)),
      h("td", { class: "c-kind" }, KINDS[tool.kind]),
      h("td", { class: "num c-cost", "data-unit": "tokens" }, num(tool.tokens)),
      h("td", { class: `num c-calls ${tool.calls_30d ? "" : "dim"}`, "data-unit": "calls" }, callsText(tool)),
      h("td", { class: "c-pin" }, pinBtn),
      h("td", { class: "c-rule" }, policyControl(tool, (policy) => apply([tool.ref], policy))));
  }

  function draw() {
    const shown = visible();
    const focus = document.activeElement?.closest?.("tr")?.dataset.ref;
    for (const ref of picked) if (!tools.some((t) => t.ref === ref)) picked.delete(ref);
    const cost = shown.reduce((sum, t) => sum + t.tokens, 0);
    count.textContent = `${plural(shown.length, "tool")}, ${num(cost)} tokens if they were all loaded at once.${currentProfile()?.read_only ? " This profile is read only, so everything that writes is blocked." : ""}`;
    if (!shown.length) body.replaceChildren(h("p", { class: "empty" }, tools.length ? "No tool matches. Try fewer filters." : "No tools yet. Plug in an app first."));
    else {
      const all = h("input", {
        type: "checkbox", "aria-label": "Select all shown", checked: shown.every((t) => picked.has(t.ref)),
        onchange: () => { shown.forEach((t) => (all.checked ? picked.add(t.ref) : picked.delete(t.ref))); draw(); },
      });
      body.replaceChildren(h("table", { class: "tools" },
        h("thead", {}, h("tr", {}, h("th", { class: "c-pick" }, all), ["App", "Tool", "Kind"].map((t) => h("th", { scope: "col" }, t)),
          h("th", { scope: "col", class: "num" }, "Tokens"), h("th", { scope: "col", class: "num" }, "Calls, 30 days"),
          h("th", { scope: "col" }, "Pin"), h("th", { scope: "col", class: "c-rule" }, "Rule"))),
        h("tbody", {}, shown.map((t) => row(t, shown)))));
      if (focus) body.querySelector(`tr[data-ref="${CSS.escape(focus)}"] .policy input:checked`)?.focus({ preventScroll: true });
    }
    drawBulk(shown);
  }

  function drawBulk() {
    bulk.hidden = !picked.size;
    bulk.replaceChildren(
      h("strong", {}, `${num(picked.size)} selected`),
      ...POLICIES.map(([id, label]) => button(label, () => apply([...picked], id), "small")),
      button("Default", () => apply([...picked], null), "small"),
      button("Clear", () => { picked.clear(); draw(); }, "link"));
  }

  drawPickers();
  load();
  const off = follow({ apps: () => { drawPickers(); load(); }, profiles: () => { drawPickers(); load(); }, resync: load });
  return {
    destroy: off,
    update(to) {
      if (to.name !== "tools") return false;
      search.value = filters.q = to.query.get("q") ?? "";
      draw();
      return true;
    },
  };
}
