// Making a key (shown once) and a key's own page.
import * as api from "./api.js";
import { ask, button, codeBlock, failed, field, h, icon, loading, run, section, select, sheet, toast } from "./ui.js";
import { currentProfile, loadProfiles, state } from "./store.js";
import { ago, day, plural } from "./format.js";
import { SCOPES, setupText } from "./setup.js";

const profileOptions = () => state.profiles.map((p) => [p.id, p.name]);

export function newKey(done) {
  const name = h("input", { type: "text", required: true, maxlength: 60, placeholder: "Claude Code on my laptop", "data-focus": true });
  const scope = select(Object.entries(SCOPES), "agent", () => { profile.closest("label").hidden = scope.value === "read"; });
  const profile = select(profileOptions(), currentProfile()?.id);
  const make = h("button", { class: "btn primary" }, "Make the key");
  const form = h("form", {
    class: "stack",
    onsubmit: (e) => {
      e.preventDefault();
      run(make, async () => {
        const { key, token } = await api.post("/keys", { name: name.value.trim(), scope: scope.value, profile_id: Number(profile.value) });
        reveal(key, token);
        done?.();
        loadProfiles().catch(() => {});
      });
    },
  }, field("Name", name, "The agent and the computer it runs on."), field("What it may do", scope), field("Profile", profile, "Which apps and tools it sees."),
  h("div", { class: "row end" }, make));
  const box = sheet({ title: "New key", body: form, wide: true });

  function reveal(key, token) {
    box.dialog.querySelector("h2").textContent = key.name;
    box.dialog.setAttribute("aria-label", key.name);
    const finish = button("Done", box.close, "primary");
    form.replaceWith(h("div", { class: "stack" },
      h("p", {}, "This is the only time the whole key is shown. Copy it, or the setup text, now."),
      codeBlock(token, "Copy the key"),
      key.scope === "read"
        ? h("p", { class: "dim" }, `Send it as “Authorization: Bearer …” to ${location.origin}/api/v1.`)
        : setupText(token),
      h("div", { class: "row end" }, finish)));
    finish.focus();
  }
}

export function keyPage(root, id) {
  const body = h("div", {}, loading());
  root.append(h("a", { class: "back", href: "#/agents" }, icon("left", 16), "Agents"), body);
  root.dataset.title = "Key";

  async function load() {
    try {
      const key = (await api.get("/keys")).keys.find((k) => k.id === id);
      if (key) draw(key);
      else body.replaceChildren(h("h1", {}, "No such key"), h("p", { class: "lead" }, "It was revoked, or never made."));
    } catch (error) {
      body.replaceChildren(failed(error, load));
    }
  }

  function draw(key) {
    const title = h("h1", {}, key.name);
    const change = async (body, target, before) => {
      try {
        const next = (await api.patch(`/keys/${key.id}`, body)).key;
        title.textContent = next.name;
        toast("Saved.");
        loadProfiles().catch(() => {});
      } catch (error) {
        toast(error.message, "bad");
        target.value = before;
      }
    };
    const name = h("input", { type: "text", value: key.name, required: true, maxlength: 60, onchange: () => { if (name.reportValidity()) change({ name: name.value.trim() }, name, key.name); } });
    const profile = select(profileOptions(), key.profile_id, (v) => change({ profile_id: Number(v) }, profile, key.profile_id));
    const used = key.last_used_at ? `Last used ${ago(key.last_used_at)}${key.last_agent ? ` by ${key.last_agent}` : ""}, ${plural(key.calls_24h, "call")} today.` : "Never used.";
    body.replaceChildren(
      h("header", { class: "page-head" }, h("div", {}, title,
        h("p", { class: "lead" }, `Starts with `, h("code", {}, key.prefix), `. Made on ${day(key.created_at)}. ${used}`)),
      button("Revoke…", async () => {
        const yes = await ask({ title: `Revoke ${key.name}?`, text: "It stops working at once, for every app. This can't be undone; you'd make a new key.", choices: [["yes", "Revoke", "danger"]] });
        if (yes) await run(null, async () => { await api.del(`/keys/${key.id}`); toast("Revoked."); location.hash = "#/agents"; });
      }, "danger")),
      h("div", { class: "pair part" }, field("Name", name), key.scope !== "read" && field("Profile", profile, SCOPES[key.scope])),
      ...(key.scope === "read" ? [] : [section("Set up an agent with it",
        h("p", { class: "dim" }, "The key itself was shown once when it was made. Put it where it says <key>. Lost it? Make a new one and revoke this one."),
        setupText("<key>"))]),
      h("p", { class: "part" }, h("a", { href: `#/log?key=${key.id}` }, "Its calls in the log")));
  }

  load();
  return {};
}
