// Allow / Ask / Block for one tool or for many, always for the profile that is picked.
import * as api from "./api.js";
import { h, icon, segmented, select } from "./ui.js";
import { currentProfile, state } from "./store.js";

export const POLICIES = [["allow", "Allow"], ["ask", "Ask"], ["block", "Block"]];
export const KINDS = { read: "Reads", write: "Writes", danger: "Dangerous" };

export const putPolicies = (refs, policy) =>
  api.put(`/profiles/${currentProfile().id}/policies`, { policies: refs.map((ref) => ({ ref, policy })) });

export function profilePicker(onchange) {
  return select(state.profiles.map((p) => [p.id, p.name]), currentProfile()?.id, (v) => {
    state.profileId = Number(v);
    onchange();
  }, { "aria-label": "Profile" });
}

// `change(policy)` saves it and resolves; policy null goes back to the default.
export function policyControl(tool, change) {
  const locked = currentProfile()?.read_only && tool.kind !== "read";
  const seg = segmented({
    label: `Rule for ${tool.ref}`, options: POLICIES, value: tool.policy, cls: "policy", disabled: locked,
    onchange: async (value) => {
      if (!(await change(value))) seg.set(tool.policy);
    },
  });
  const reset = h("button", {
    type: "button", class: "plain reset", "aria-label": `Back to the default for ${tool.ref}`, title: "Back to the default",
    onclick: () => change(null),
  }, icon("back", 15));
  if (tool.policy_from !== "profile") reset.style.visibility = "hidden";
  if (locked) seg.title = "This profile is read only.";
  return h("div", { class: "policy-cell" }, reset, seg);
}

// How many calls, how many of them failed.
export const callsText = (tool) =>
  tool.calls_30d ? `${tool.calls_30d}${tool.errors_30d ? `, ${tool.errors_30d} failed` : ""}` : "never";
