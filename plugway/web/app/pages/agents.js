// Agents: the keys they sign in with and the profiles that say what a key may see and do.
import * as api from "../api.js";
import { button, debounce, failed, h, loading } from "../ui.js";
import { appBySlug, follow, state } from "../store.js";
import { ago, num, plural } from "../format.js";
import { keyPage, newKey } from "../keys.js";
import { newProfile, profilePage } from "../profiles.js";
import { SCOPES } from "../setup.js";

function appsText(profile) {
  const { apps } = profile;
  if (apps === "all") return "All apps";
  if (!apps.length) return "No apps";
  const names = apps.map((s) => appBySlug(s)?.name ?? s);
  return names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
}

export function mount(root, at) {
  const [kind, id] = at.args;
  if (kind === "key") return keyPage(root, Number(id));
  if (kind === "profile") return profilePage(root, Number(id));

  const keys = h("div", {}, loading());
  const profiles = h("div", {});
  root.append(
    h("header", { class: "page-head" }, h("div", {}, h("h1", {}, "Agents"),
      h("p", { class: "lead" }, "Each agent signs in with its own key. The key's profile says what it may see and do."))),
    h("div", { class: "columns" },
      h("section", {}, h("div", { class: "col-head" }, h("h2", {}, "Keys"), button("New key", () => newKey(load), "small primary")), keys),
      h("section", {}, h("div", { class: "col-head" }, h("h2", {}, "Profiles"), button("New profile", newProfile, "small")), profiles)));

  async function load() {
    try {
      const { keys: list } = await api.get("/keys");
      keys.replaceChildren(list.length
        ? h("ul", { class: "rows" }, list.map((k) => h("li", {}, h("a", { class: "row-link", href: `#/agents/key/${k.id}` },
          h("strong", {}, k.name), h("span", { class: "side" }, k.calls_24h ? `${plural(k.calls_24h, "call")} today` : "no calls today"),
          h("small", {}, `${k.scope === "agent" ? `Profile ${k.profile_name}` : SCOPES[k.scope].split(":")[0]} · ${k.last_used_at ? `${k.last_agent ?? "unknown agent"}, ${ago(k.last_used_at)}` : "never used"}`)))))
        : h("p", { class: "empty" }, "No keys yet. Make one for your first agent."));
    } catch (error) {
      keys.replaceChildren(failed(error, load));
    }
  }

  function drawProfiles() {
    profiles.replaceChildren(h("ul", { class: "rows" }, state.profiles.map((p) => h("li", {}, h("a", { class: "row-link", href: `#/agents/profile/${p.id}` },
      h("strong", {}, p.name, p.is_default && h("span", { class: "tag" }, "default")),
      h("span", { class: "side" }, `${num(p.tokens.total)} tokens at the start`),
      h("small", {}, [appsText(p), p.mode === "direct" ? "every tool listed" : "six tools", p.read_only && "read only", plural(p.keys, "key")].filter(Boolean).join(" · ")))))));
  }

  load();
  drawProfiles();
  if (at.query.has("new")) {
    history.replaceState(null, "", "#/agents");
    newKey(load);
  }
  return { destroy: follow({ profiles: () => { drawProfiles(); load(); }, resync: load, call: debounce(load, 1500) }) };
}
