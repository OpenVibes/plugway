// How Plugway reaches an app: address, key, power unit, and who else uses it.
import * as api from "./api.js";
import { button, field, h, run, select, sheet, tick, toast } from "./ui.js";
import { on, putApp } from "./store.js";
import { patchApp } from "./appedit.js";
import { ago } from "./format.js";

export const AUTH = [["bearer", "As a bearer token"], ["header", "In a header of its own"], ["none", "No key"]];

export function connection(app, changed) {
  const el = h("dl", { class: "facts" });
  let units = null;

  const fact = (name, ...value) => [h("dt", {}, name), h("dd", {}, ...value)];

  function draw() {
    const http = app.transport === "http";
    el.replaceChildren(
      ...(http
        ? [
          ...fact("Address", h("code", {}, app.url), button("Change", editAddress, "link")),
          ...fact("Key", app.auth === "none" ? "Not needed" : app.has_key ? h("span", {}, "Ends in ", h("code", {}, app.key_tail)) : "Missing",
            app.auth !== "none" && button(app.has_key ? "Replace" : "Add", replaceKey, "link")),
        ]
        : [
          ...fact("Command", h("code", {}, [app.command, ...app.args].join(" "))),
          ...fact("Variables", app.env_names.length ? h("span", {}, h("code", {}, app.env_names.join(", ")), h("span", { class: "dim" }, " (values are never shown)")) : "None"),
        ]),
      ...fact("Power", powerFact()),
      ...fact("Used outside agents", outside()),
      ...fact("Tools read", h("span", {}, ago(app.refreshed_at)), app.latency_ms !== null && h("span", { class: "dim" }, `answers in ${app.latency_ms} ms`)));
  }

  function powerFact() {
    if (app.power.kind === "stdio") return "Plugway starts it by itself.";
    if (!units) return app.power.unit || "Not linked";
    if (!units.connected) {
      return h("span", {}, app.power.unit || "Not linked", h("span", { class: "dim" }, ` · ${units.error || "The power helper isn't running."} `), h("a", { href: "#/settings" }, "Settings"));
    }
    const free = units.units.filter((u) => !u.app || u.app === app.slug);
    return select([["", "Not linked: it runs all the time"], ...free.map((u) => [u.id, `${u.name} (${u.id})`])], app.power.unit || "",
      async (unit) => { if (!(await patchApp(app, { unit }))) draw(); }, { "aria-label": "Power unit" });
  }

  function outside() {
    const what = h("input", {
      type: "text", value: app.outside_note, maxlength: 200, placeholder: "What uses it? For example: the scanner on my phone", "aria-label": "What uses it",
      onchange: () => patchApp(app, { outside_note: what.value.trim() }), hidden: !app.outside_use,
    });
    return h("div", { class: "stack" }, tick("Something else uses it too, so warn me before its server stops", app.outside_use, async (outside_use) => {
      what.hidden = !outside_use;
      await patchApp(app, { outside_use });
    }), what);
  }

  function edit(title, fields, read) {
    const form = h("form", { class: "stack", onsubmit: (e) => {
      e.preventDefault();
      run(save, async () => {
        putApp((await api.patch(`/apps/${app.slug}`, read())).app);
        toast("Saved.");
        box.close();
      });
    } }, fields);
    const save = h("button", { class: "btn primary" }, "Save");
    form.append(h("div", { class: "row end" }, save));
    const box = sheet({ title, body: form });
  }

  function editAddress() {
    const url = h("input", { type: "url", value: app.url, required: true, "data-focus": true });
    const auth = select(AUTH, app.auth, () => { header.parentElement.hidden = auth.value !== "header"; });
    const header = h("input", { type: "text", value: app.header_name, placeholder: "X-Api-Key" });
    edit("Address", [field("Address", url), field("How the key is sent", auth), field("Header name", header)],
      () => ({ url: url.value.trim(), auth: auth.value, header_name: auth.value === "header" ? header.value.trim() : "" }));
    header.parentElement.hidden = app.auth !== "header";
  }

  function replaceKey() {
    const key = h("input", { type: "password", autocomplete: "off", required: true, "data-focus": true });
    edit(`Key for ${app.name}`, [field("New key", key, "It is stored encrypted and never shown again.")], () => ({ key: key.value.trim() }));
  }

  const off = on("app", (next) => {
    if (next.id !== app.id) return;
    const same = JSON.stringify([next.url, next.auth, next.key_tail, next.has_key, next.power, next.outside_use, next.refreshed_at])
      === JSON.stringify([app.url, app.auth, app.key_tail, app.has_key, app.power, app.outside_use, app.refreshed_at]);
    app = next;
    changed(next);
    if (!same) draw();
  });
  draw();
  if (app.power.kind !== "stdio") {
    api.get("/power/units").then((answer) => { units = answer; draw(); }, () => {});
  }
  return { el, destroy: off };
}
