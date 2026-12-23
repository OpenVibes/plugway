// A profile's page: what its keys see and may do, and exactly what an agent gets at the start.
import * as api from "./api.js";
import { add, ask, button, failed, field, h, icon, loading, run, section, segmented, select, sheet, tick, toast } from "./ui.js";
import { appBySlug, follow, loadProfiles, state } from "./store.js";
import { num, words } from "./format.js";
import { sock } from "./sock.js";

export function newProfile() {
  const name = h("input", { type: "text", required: true, maxlength: 40, placeholder: "Small local model", "data-focus": true });
  const make = h("button", { class: "btn primary" }, "Make the profile");
  const box = sheet({
    title: "New profile",
    body: h("form", {
      class: "stack",
      onsubmit: (e) => {
        e.preventDefault();
        run(make, async () => {
          const { profile } = await api.post("/profiles", { name: name.value.trim() });
          await loadProfiles();
          box.close();
          location.hash = `#/agents/profile/${profile.id}`;
        });
      },
    }, field("Name", name, "It starts with every app and the default rules. You choose the rest next."), h("div", { class: "row end" }, make)),
  });
}

export function preview(data) {
  return h("div", { class: "preview" },
    h("p", {}, h("strong", {}, `${num(data.tokens.total)} tokens`), ` at the start of a session: ${num(data.tokens.instructions)} of instructions and ${num(data.tokens.tools)} of tools. One by one, the same apps would cost ${num(data.tokens.direct)}.`),
    h("h3", {}, `Instructions (${num(words(data.instructions))} words)`),
    h("pre", { class: "paper", tabindex: "0" }, data.instructions),
    h("h3", {}, `Tools (${data.tools.length})`),
    h("dl", { class: "preview-tools" }, data.tools.map((t) => [
      h("dt", {}, h("code", {}, t.name), h("span", { class: "dim" }, ` ${num(t.tokens)} tokens`)), h("dd", {}, t.description)])));
}

export function profilePage(root, id) {
  const head = h("div", {});
  const form = h("div", {});
  const seen = h("div", {}, loading());
  root.dataset.title = "Profile";
  root.append(h("a", { class: "back", href: "#/agents" }, icon("left", 16), "Agents"), head,
    h("div", { class: "columns wide-right" }, form, section("What an agent gets", seen)));
  const find = () => state.profiles.find((p) => p.id === id);
  let profile = find();

  async function change(body) {
    try {
      profile = (await api.patch(`/profiles/${id}`, body)).profile;
      await loadProfiles();
    } catch (error) {
      toast(error.message, "bad");
      draw();
    }
    loadPreview();
  }

  async function loadPreview() {
    try {
      seen.replaceChildren(preview(await api.get(`/profiles/${id}/preview`)));
    } catch (error) {
      seen.replaceChildren(failed(error, loadPreview));
    }
  }

  function draw() {
    if (!profile) {
      head.replaceChildren(h("h1", {}, "No such profile"));
      form.replaceChildren();
      seen.parentElement.hidden = true;
      return;
    }
    head.replaceChildren(h("header", { class: "page-head" }, h("h1", {}, profile.name), !profile.is_default && button("Delete…", remove, "danger")));
    const name = h("input", { type: "text", required: true, maxlength: 40, value: profile.name, onchange: () => { if (name.reportValidity()) change({ name: name.value.trim() }); } });
    const all = profile.apps === "all";
    const sleepers = state.apps.filter((a) => a.mode === "on_demand" && (all || profile.apps.includes(a.slug)));
    form.replaceChildren();
    add(form, [
      field("Name", name),
      group("Apps it sees",
        segmented({
          label: "Apps it sees", value: all ? "all" : "some", options: [["all", "All, new ones too"], ["some", "Only these"]],
          onchange: (v) => change({ apps: v === "all" ? "all" : state.apps.map((a) => a.slug) }),
        }),
        !all && h("div", { class: "picks" }, state.apps.map((app) => h("label", { class: "pick" },
          h("input", { type: "checkbox", checked: profile.apps.includes(app.slug), onchange: (e) => change({ apps: e.target.checked ? [...profile.apps, app.slug] : profile.apps.filter((s) => s !== app.slug) }) }),
          sock(app.state, { size: 30, color: app.color }), h("span", {}, app.name))))),
      state.sets.length > 0 && field("Tied to a set", select([["", "No set"], ...state.sets.map((s) => [s.id, s.name])], profile.set_id ?? "", (v) => change({ set_id: v ? Number(v) : null }), {}), "It then sees only that set's apps."),
      group("How tools are listed", segmented({
        label: "How tools are listed", value: profile.mode, cls: "modes two",
        options: [["compact", "Six tools", "The agent looks for what it needs. Best for most."], ["direct", "Every tool", "Each allowed tool is listed from the start. Costs more."]],
        onchange: (mode) => change({ mode }),
      })),
      tick("Read only: block every tool that writes", profile.read_only, (read_only) => change({ read_only })),
      sleepers.length > 0 && group("When it needs an app that's asleep", h("ul", { class: "wake-rules" }, sleepers.map((app) => h("li", {}, h("span", {}, app.name),
        select([["", `As the app says (${app.wake_rule === "ask" ? "ask me" : "wakes by itself"})`], ["auto", "Wakes by itself"], ["ask", "Ask me first"]], profile.wake[app.slug] ?? "", (v) => {
          const wake = { ...profile.wake };
          if (v) wake[app.slug] = v;
          else delete wake[app.slug];
          change({ wake });
        }, { "aria-label": `When it needs ${app.name}` }))))),
      group("Pinned tools", profile.pins.length
        ? h("ul", { class: "pins" }, profile.pins.map((ref) => h("li", {}, h("code", {}, ref), button("Unpin", () => change({ pins: profile.pins.filter((p) => p !== ref) }), "link"))))
        : h("p", { class: "dim" }, "None. Pin a tool on the Tools page to list it from the start.")),
      h("p", {}, h("a", { href: "#/tools", onclick: () => { state.profileId = id; } }, "Allow, ask or block single tools")),
    ]);
  }

  async function remove() {
    if (!(await ask({ title: `Delete ${profile.name}?`, text: "Only a profile that no key uses can be deleted.", choices: [["yes", "Delete", "danger"]] }))) return;
    await run(null, async () => {
      await api.del(`/profiles/${id}`);
      location.hash = "#/agents";
      await loadProfiles();
    });
  }

  draw();
  if (profile) loadPreview();
  return { destroy: follow({ profiles() { profile = find() ?? profile; draw(); }, resync: loadPreview }) };
}

function group(label, ...children) {
  return h("div", { class: "field group" }, h("span", { class: "field-label" }, label), children);
}
