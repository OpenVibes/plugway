// An app's tools, grouped by what they can do, with the rule each has in the chosen profile.
import * as api from "./api.js";
import { h, toast } from "./ui.js";
import { currentProfile, on, state } from "./store.js";
import { num } from "./format.js";
import { callsText, KINDS, policyControl, profilePicker, putPolicies } from "./policy.js";

export function appTools(app, tools) {
  const list = h("div", {});
  const pick = h("span", {});
  const el = h("div", {}, h("div", { class: "line" }, h("span", {}, "Rules for the profile"), pick), list);

  // `tools` came with the default profile's rules; another profile's are fetched.
  async function reload() {
    try {
      tools = (await api.get(`/tools${api.query({ app: app.slug, profile: currentProfile()?.id })}`)).tools;
      draw();
    } catch (error) {
      toast(error.message, "bad");
    }
  }

  function change(tool, row) {
    return async (policy) => {
      try {
        await putPolicies([tool.ref], policy);
        if (policy === null) await reload();
        else {
          Object.assign(tool, { policy, policy_from: "profile" });
          row().replaceWith(toolRow(tool));
        }
        return true;
      } catch (error) {
        toast(error.message, "bad");
        return false;
      }
    };
  }

  function toolRow(tool) {
    const row = h("li", { class: "tool-row", "data-ref": tool.ref },
      h("div", { class: "tool-what" }, h("code", {}, tool.name), h("p", { class: "dim" }, tool.description)),
      h("span", { class: "tool-num" }, `${num(tool.tokens)} tokens`),
      h("span", { class: "tool-num" }, tool.calls_30d ? `${callsText(tool)} in 30 days` : "never called"),
      policyControl(tool, change(tool, () => row)));
    return row;
  }

  function draw() {
    const open = document.activeElement?.closest?.(".tool-row")?.dataset.ref;
    pick.replaceChildren(profilePicker(reload));
    list.replaceChildren(...Object.entries(KINDS).flatMap(([kind, label]) => {
      const some = tools.filter((t) => t.kind === kind);
      return some.length ? [h("h3", {}, `${label} (${some.length})`), h("ul", { class: "tool-rows" }, some.map(toolRow))] : [];
    }));
    if (!tools.length) list.replaceChildren(h("p", { class: "dim" }, "No tools read yet. Refresh its tools below."));
    if (open) list.querySelector(`[data-ref="${CSS.escape(open)}"] input:checked`)?.focus();
  }

  draw();
  if (state.profileId && !currentProfile()?.is_default) reload();
  const off = on("profiles", reload);
  return { el, destroy: off };
}
