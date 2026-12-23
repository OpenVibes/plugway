// ⌘K: one box that jumps to any app, tool, set or page.
import * as api from "./api.js";
import { h } from "./ui.js";
import { state } from "./store.js";
import { stateWords } from "./format.js";
import { sock } from "./sock.js";

const PAGES = [
  ["Sockets", "#/"], ["Sets", "#/sets"], ["Tools", "#/tools"], ["Agents", "#/agents"], ["Approvals", "#/approvals"],
  ["Log", "#/log"], ["Usage", "#/log/usage"], ["Instructions", "#/instructions"], ["Import", "#/import"],
  ["Activity", "#/activity"], ["Settings", "#/settings"], ["Trash", "#/trash"], ["Plug in an app", "#/?plug=1"],
];

let tools = [];
let isOpen = false;

export function openJump() {
  if (isOpen) return;
  isOpen = true;
  let active = 0;
  let found = [];
  const list = h("div", { id: "jump-list", role: "listbox", "aria-label": "Results" });
  const input = h("input", {
    type: "text", role: "combobox", "aria-expanded": "true", "aria-controls": "jump-list", autocomplete: "off",
    spellcheck: "false", placeholder: "App, tool, set or page", "aria-label": "Jump to",
    oninput: () => { active = 0; draw(); }, onkeydown: keys,
  });
  const dialog = h("dialog", { class: "jump", "aria-label": "Jump to" }, input, list);
  dialog.addEventListener("close", () => { isOpen = false; dialog.remove(); });
  dialog.addEventListener("mousedown", (e) => { if (e.target === dialog) dialog.close(); });
  document.body.append(dialog);
  dialog.showModal();
  input.focus();

  function items() {
    return [
      ...state.apps.map((a) => ({
        group: "Apps", label: a.name, more: stateWords(a), text: `${a.name} ${a.slug} ${a.about}`, to: `#/app/${a.slug}`,
        mark: () => sock(a.state, { size: 26, color: a.color }),
      })),
      ...PAGES.map(([label, to]) => ({ group: "Pages", label, text: label, to })),
      ...state.sets.map((s) => ({ group: "Sets", label: s.name, more: s.on ? "On" : "Off", text: s.name, to: "#/sets" })),
      ...tools.map((t) => ({
        group: "Tools", label: t.ref, more: t.title, text: `${t.ref} ${t.title} ${t.description}`, mono: true,
        to: `#/tools?q=${encodeURIComponent(t.ref)}`,
      })),
    ];
  }

  function draw() {
    const asked = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    found = items().filter((i) => asked.every((w) => i.text.toLowerCase().includes(w)));
    if (!asked.length) found = found.filter((i) => i.group !== "Tools");
    const first = asked.join(" ");
    if (first) found.sort((a, b) => b.label.toLowerCase().startsWith(first) - a.label.toLowerCase().startsWith(first));
    const order = [...new Set(found.map((i) => i.group))];
    found.sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group));
    found = found.slice(0, 40);
    let group = "";
    list.replaceChildren(...found.flatMap((item, i) => {
      const row = h("div", {
        id: `jump-${i}`, role: "option", "aria-selected": String(i === active), class: "jump-row",
        onpointermove: () => { if (active !== i) { active = i; mark(); } },
        onclick: () => go(item),
      }, item.mark?.(), h("span", { class: item.mono ? "mono" : "" }, item.label), item.more && h("small", {}, item.more));
      const head = item.group !== group && h("p", { class: "jump-group" }, item.group);
      group = item.group;
      return head ? [head, row] : [row];
    }));
    if (!found.length) list.replaceChildren(h("p", { class: "jump-none" }, "Nothing by that name."));
    mark();
  }

  function mark() {
    list.querySelectorAll(".jump-row").forEach((row, i) => row.setAttribute("aria-selected", String(i === active)));
    input.setAttribute("aria-activedescendant", found.length ? `jump-${active}` : "");
  }

  function keys(e) {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (by && found.length) {
      e.preventDefault();
      active = (active + by + found.length) % found.length;
      mark();
      list.querySelector(`#jump-${active}`).scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && found[active]) {
      e.preventDefault();
      go(found[active]);
    }
  }

  function go(item) {
    dialog.close();
    location.hash = item.to;
  }

  draw();
  api.get("/tools").then((r) => { tools = r.tools; if (isOpen) draw(); }, () => {});
}
