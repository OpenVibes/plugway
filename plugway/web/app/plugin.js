// Plug in an app: from the list of apps found here, by address, or by command. Test reads it before it is saved.
import * as api from "./api.js";
import { button, failed, field, h, loading, run, segmented, select, sheet, tick, toast } from "./ui.js";
import { loadApps } from "./store.js";
import { num, plural } from "./format.js";
import { sock } from "./sock.js";
import { AUTH } from "./appconn.js";

let isOpen = false;

export function openPlugIn() {
  if (isOpen) return;
  isOpen = true;
  const pane = h("div", {});
  const ways = { found: foundPane, address: addressPane, command: commandPane };
  const show = (way) => pane.replaceChildren(ways[way](done));
  const box = sheet({
    title: "Plug in an app",
    wide: true,
    body: [segmented({
      label: "How", value: "found", onchange: show,
      options: [["found", h("b", { class: "way" }, "Found", h("span", { class: "wide-only" }, " on this server"))], ["address", "By address"], ["command", "By command"]],
    }), pane],
    onclose: () => { isOpen = false; },
  });
  show("found");

  async function done(app) {
    toast(`${app.name} is plugged in.`);
    await loadApps().catch(() => {});
    box.close();
    location.hash = `#/app/${app.slug}`;
  }
}

function foundPane(done) {
  const root = h("div", {}, loading());
  async function load() {
    try {
      const { apps } = await api.get("/catalog");
      const order = [...apps].sort((a, b) => (a.plugged - b.plugged) || (b.found - a.found));
      root.replaceChildren(
        h("p", { class: "dim" }, apps.some((c) => c.found)
          ? "Apps Plugway knows. The ones that answer on this server come first and only need their key."
          : "None of the apps Plugway knows answers on this server. Plug in any other app by its address or by a command."),
        h("ul", { class: "catalog" }, order.map((c) => entry(c, done))));
      if (!apps.length) root.replaceChildren(h("p", { class: "dim" }, "Nothing known here. Use an address or a command."));
    } catch (error) {
      root.replaceChildren(failed(error, load));
    }
  }
  load();
  return root;
}

function entry(item, done) {
  const form = h("div", { hidden: true });
  const state = item.plugged ? "Plugged in" : item.found ? "Running here" : "Not found here";
  const toggle = button("Plug in", () => {
    form.hidden = !form.hidden;
    toggle.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.childElementCount) form.append(addressPane(done, item));
    if (!form.hidden) form.querySelector("input[type=password], input")?.focus();
  }, "small", { "aria-expanded": "false", "aria-label": `Plug in ${item.name}` });
  return h("li", {},
    h("div", { class: "catalog-row" }, sock(item.found || item.plugged ? "on" : "off", { size: 40, color: item.color }),
      h("div", {}, h("strong", {}, item.name), h("p", { class: "dim" }, item.about)),
      h("span", { class: "dim" }, state), item.plugged ? h("a", { href: `#/app/${item.slug}` }, "Open") : toggle),
    form);
}

function addressPane(done, known = null) {
  const url = h("input", { type: "url", required: true, value: known?.url ?? "", placeholder: "http://127.0.0.1:8000/mcp" });
  const auth = select(AUTH, "bearer", drawAuth);
  const header = h("input", { type: "text", placeholder: "X-Api-Key" });
  const key = h("input", { type: "password", autocomplete: "off", placeholder: known?.key_prefix ? `${known.key_prefix}…` : "" });
  const keyField = field("Key", key, known?.key_where || "Stored encrypted and never shown again.");
  const addressField = field("Address", url, known ? "It doesn't answer here. Change this if it runs somewhere else." : "The app's MCP address. It usually ends in /mcp.");
  const headerField = field("Header name", header);
  function drawAuth() {
    headerField.hidden = auth.value !== "header";
    keyField.hidden = auth.value === "none";
  }
  drawAuth();
  return form({
    done, known,
    fields: known?.found ? [keyField] : [addressField, !known && field("How the key is sent", auth), headerField, keyField],
    read: () => ({
      transport: "http", url: url.value.trim(), auth: auth.value,
      ...(auth.value === "header" && { header_name: header.value.trim() }),
      ...(auth.value !== "none" && { key: key.value.trim() }),
    }),
  });
}

function commandPane(done) {
  const command = h("input", { type: "text", required: true, class: "mono", placeholder: "npx -y @example/mcp-server", spellcheck: "false" });
  const env = h("textarea", { rows: 3, class: "mono", placeholder: "API_KEY=…", spellcheck: "false" });
  return form({
    done,
    fields: [
      field("Command", command, "Plugway runs it in the tray, a separate container, only while an agent needs it. Programs started here can reach the internet and your network, but none of Plugway's data. They can read each other's environment variables."),
      field("Environment variables", env, "One per line, NAME=value. The values are stored encrypted and never shown again."),
    ],
    read() {
      const [program, ...args] = splitCommand(command.value);
      const pairs = env.value.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
        const at = l.indexOf("=");
        if (at < 1) throw new Error(`“${l}” isn't NAME=value.`);
        return [l.slice(0, at).trim(), l.slice(at + 1).trim()];
      });
      return { transport: "stdio", command: program, args, env: Object.fromEntries(pairs) };
    },
  });
}

// Splits like a shell does for plain words and quotes; nothing is expanded.
export function splitCommand(text) {
  return [...text.trim().matchAll(/(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|(\S+))/g)]
    .map(([, double, single, plain]) => double?.replace(/\\(.)/g, "$1") ?? single ?? plain);
}

function form({ fields, read, done, known = null }) {
  const name = h("input", { type: "text", required: true, value: known?.name ?? "", maxlength: 60 });
  const about = h("input", { type: "text", value: known?.about ?? "", maxlength: 200 });
  const outside = tick("Something else uses it too, so warn me before it goes off", false);
  const result = h("p", { class: "result", role: "status" });
  const force = tick("Plug it in even though it can't be read now", false);
  force.hidden = true;

  const test = button("Test", async (e) => {
    // A test only needs the address or command; the name isn't needed until it is saved.
    name.required = false;
    const ready = el.reportValidity();
    name.required = true;
    if (!ready) return;
    result.className = "result";
    result.textContent = "Reading its tools…";
    e.target.disabled = true;
    try {
      const seen = await api.post("/apps/test", body());
      result.classList.add("good");
      result.textContent = `${seen.server}: ${plural(seen.tools, "tool")}, ${num(seen.tokens_direct)} tokens if loaded directly.`;
      if (!name.value) name.value = seen.server;
      if (!about.value) about.value = seen.about;
    } catch (error) {
      result.classList.add("bad");
      result.textContent = error.message;
    }
    e.target.disabled = false;
  });
  const save = h("button", { class: "btn primary" }, "Plug in");
  const body = () => ({
    ...read(), name: name.value.trim(), about: about.value.trim(),
    ...(known && { color: known.color }),
    ...(outside.querySelector("input").checked && { outside_use: true }),
    ...(force.querySelector("input").checked && { force: true }),
  });
  const el = h("form", {
    class: "stack plug-form",
    onsubmit: (e) => {
      e.preventDefault();
      run(save, async () => {
        try {
          const { app } = await api.post("/apps", body());
          await done(app);
        } catch (error) {
          result.className = "result bad";
          result.textContent = error.message;
          if (error.status === 502) force.hidden = false;
        }
      });
    },
  }, fields,
  !known && h("div", { class: "pair" }, field("Name", name, "Test fills this in."), field("What it's for", about, "Agents read this line.")),
  !known && outside, result, force, h("div", { class: "row end" }, test, save));
  return el;
}
