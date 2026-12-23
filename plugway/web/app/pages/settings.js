// Limits, links to other apps, the two helpers, how it looks, and your account.
import * as api from "../api.js";
import { ask, button, codeBlock, failed, field, h, loading, run, section, segmented, tick, toast } from "../ui.js";
import { follow, state } from "../store.js";
import { plural } from "../format.js";
import { PASSWORD_HINT, PASSWORD_MIN } from "./auth.js";

const LIMITS = [
  ["answer_limit", "Longest answer", "characters", 1000, 200000, "Longer answers are cut and paged."],
  ["ask_wait_s", "Wait for your answer", "seconds", 0, 120, "How long a call waits for you before the agent is told to try again."],
  ["call_timeout_s", "Longest call", "seconds", 5, 900, "After this a call counts as failed."],
  ["wake_timeout_s", "Longest wake-up", "seconds", 5, 600, "After this an app that doesn't answer counts as down."],
  ["log_days", "Keep the log for", "days", 1, 365, "Older calls are deleted."],
];
const LINKS = {
  pingmail: ["Ping Mail", "Sends each new approval as a question you can answer from your mail app."],
  webyard: ["WebYard", "Marks an app's site as paused while the app sleeps."],
};

export function mount(root) {
  const body = h("div", {}, loading());
  let drawn = "";
  let typed = false;
  body.addEventListener("input", (e) => { typed ||= Boolean(e.target.closest("form")); });
  root.append(h("h1", {}, "Settings"), body);

  // `settings` arrives with every change anywhere: only a real difference may redraw the forms, and never a half-typed one.
  async function load(mine = true) {
    try {
      const answer = await api.get("/settings");
      const now = JSON.stringify(answer);
      if (!mine && (now === drawn || typed)) return;
      drawn = now;
      typed = false;
      draw(answer);
    } catch (error) {
      body.replaceChildren(failed(error, () => load()));
    }
  }

  function draw(s) {
    body.replaceChildren(
      section("Look", segmented({ label: "Theme", value: window.plugwayTheme.get(), options: [["system", "Like the system"], ["dark", "Dark"], ["light", "Light"]], onchange: window.plugwayTheme.set })),
      section("Limits", limits(s)),
      section("Power helper", h("p", {}, s.helper.connected
        ? `Running, and it can switch ${plural(s.helper.units, "thing")} on and off.`
        : `Not running. ${s.helper.error || "Without it Plugway can't start or stop the apps on this server."}`),
      h("details", { open: !s.helper.connected }, h("summary", {}, "How to install it"),
        h("p", {}, "On the server, as the user who runs the apps. It only switches what you list, and takes no other command."),
        codeBlock(`mkdir -p ~/.local/bin && curl -fsSL ${location.origin}/power.py -o ~/.local/bin/plugway-power && chmod +x ~/.local/bin/plugway-power`),
        codeBlock("plugway-power add compose ~/apps/my-app\nplugway-power check\nplugway-power install-service"))),
      section("Tray", h("p", {}, s.tray.connected
        ? "Running. Apps you plugged in by command start in it. Programs started here can reach the internet and your network, but none of Plugway's data."
        : `Not running. ${s.tray.error || "Apps plugged in by command can't start."}`),
      !s.tray.connected && codeBlock("docker compose up -d tray")),
      section("Links", Object.keys(LINKS).map((name) => link(name, s.links[name]))),
      account(),
      h("p", { class: "dim part" }, `Plugway ${s.version}. ${s.public_url ? `Agents reach it at ${s.public_url}. ` : ""}Times are kept in ${s.timezone}. `, h("a", { href: "/api/docs" }, "API")));
  }

  function limits(s) {
    const inputs = LIMITS.map(([key, , , min, max]) => h("input", { type: "number", min, max, required: true, name: key, value: s[key] }));
    const save = h("button", { class: "btn primary" }, "Save");
    return h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        run(save, async () => {
          await api.patch("/settings", Object.fromEntries(inputs.map((i) => [i.name, Number(i.value)])));
          typed = false;
          toast("Saved.");
        });
      },
    }, h("div", { class: "limits" }, LIMITS.map(([, label, unit, , , hint], i) => field(label, h("span", { class: "unit" }, inputs[i], unit), hint))), h("div", {}, save));
  }

  function link(name, value) {
    const [title, about] = LINKS[name];
    const url = h("input", { type: "url", value: value.url ?? "", placeholder: "https://my-server" });
    const key = h("input", { type: "password", autocomplete: "off", placeholder: value.has_key ? "Saved. Type to replace it." : "" });
    const enabled = tick("Use it", value.on);
    const result = h("p", { class: `result ${value.error ? "bad" : ""}`, role: "status" }, value.error);
    const save = h("button", { class: "btn small" }, "Save");
    const test = button("Test", () => run(test, async () => {
      const { ok, detail } = await api.post(`/settings/links/${name}/test`);
      result.className = `result ${ok ? "good" : "bad"}`;
      result.textContent = detail;
    }), "small");
    return h("form", {
      class: "stack link-form",
      onsubmit: (e) => {
        e.preventDefault();
        run(save, async () => {
          await api.patch("/settings", { links: { [name]: { url: url.value.trim(), on: enabled.querySelector("input").checked, ...(key.value && { key: key.value.trim() }) } } });
          toast("Saved.");
          await load();
        });
      },
    }, h("h3", {}, title), h("p", { class: "dim" }, about), h("div", { class: "pair" }, field("Address", url), field("Key", key)), result, h("div", { class: "row" }, enabled, save, test));
  }

  function account() {
    const current = h("input", { type: "password", autocomplete: "current-password", required: true });
    const next = h("input", { type: "password", autocomplete: "new-password", required: true, minlength: PASSWORD_MIN });
    const save = h("button", { class: "btn" }, "Change the password");
    const form = h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        run(save, async () => {
          await api.post("/auth/password", { current: current.value, new: next.value });
          form.reset();
          typed = false;
          toast("Changed. Every other session is signed out.");
        });
      },
    },
    // Lets password managers know whose password this is.
    h("input", { type: "email", autocomplete: "username", value: state.me.email, hidden: true, readOnly: true }),
    h("div", { class: "pair" }, field("Current password", current), field("New password", next, PASSWORD_HINT)),
    h("div", { class: "row" }, save, button("Sign out everywhere…", async () => {
      const yes = await ask({ title: "Sign out everywhere?", text: "Every browser and phone has to sign in again, this one too. Agents' keys keep working.", choices: [["yes", "Sign out everywhere", "danger"]] });
      if (yes) await run(null, async () => { await api.post("/auth/logout-all"); window.dispatchEvent(new Event("signed-out")); });
    })));
    return section("Your account", h("p", {}, state.me.email), form);
  }

  load();
  return { destroy: follow({ settings: () => load(false), resync: () => load(false) }) };
}
